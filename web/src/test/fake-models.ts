// A stand-in for the models and their costs: OpenRouter's key with what its next tests answer, the list with invented
// names, the two picked, the limits, and what the month cost.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";
import { secret } from "@/test/fake-settings";

type Choices = Schemas["ChoicesView"];
type Limit = Schemas["LimitView"];

const model = (id: string, name: string, read: number, written: number, tools = true) => ({
  model: id,
  name,
  read_per_million: read,
  written_per_million: written,
  context_tokens: 200_000,
  tools,
  sees: false,
});

export const MODELS: Schemas["ModelView"][] = [
  model("cedar/large", "Cedar Large", 3, 15),
  model("cedar/small", "Cedar Small", 0.3, 1.2),
  model("cedar/tiny", "Cedar Tiny", 0, 0, false),
];

export const SPEECH: Schemas["SpeechModelView"][] = [
  { model: "cedar/voice", name: "Cedar Voice", per_hour: 0.1 },
  { model: "cedar/scribe", name: "Cedar Scribe", per_hour: 0.4 },
];

export const EMBEDDINGS: Schemas["EmbeddingModelView"][] = [
  { model: "cedar/find", name: "Cedar Find", read_per_million: 0.015 },
  { model: "cedar/find-large", name: "Cedar Find Large", read_per_million: 0.09 },
];

export const VOICES: Schemas["VoiceModelView"][] = [
  { model: "cedar/say", name: "Cedar Say", per_brief: 0.02, voices: ["anna", "tom"] },
  { model: "cedar/hum", name: "Cedar Hum", per_brief: 0.08, voices: ["one"] },
];

const ROLES: Choices["roles"] = [
  { role: "chat", follows: "main", own: null },
  { role: "research", follows: "main", own: null },
  { role: "classifier", follows: "cheap", own: null },
  { role: "speech_to_text", follows: "cheapest_speech", own: null },
  { role: "embeddings", follows: null, own: null },
  { role: "text_to_speech", follows: null, own: null, voice: null },
];

export const NOTHING_PICKED: Choices = {
  main: null,
  cheap: null,
  cheapest_speech: "cedar/voice",
  roles: ROLES,
  gone: [],
};
export const PICKED: Choices = { ...NOTHING_PICKED, main: "cedar/large", cheap: "cedar/small" };
/** With one that reads aloud, so there is Listen. */
export const READS: Choices = {
  ...PICKED,
  roles: ROLES.map((each) =>
    each.role === "text_to_speech" ? { ...each, own: "cedar/say", voice: "anna" } : each,
  ),
};

export interface FakeModels {
  secrets: Schemas["SecretView"][];
  /** The refusals of the key's next tests; none left: it works. */
  refusals: string[];
  list: Schemas["ModelView"][];
  choices: Choices;
  limit: number;
  used: number;
  /** The limits of a space, a project or a routine. */
  limits: Limit[];
  breakdown: Omit<Schemas["Breakdown"], "month" | "total">;
  /** Every write but the key's value, by "METHOD /path". */
  writes: [string, unknown][];
  /** The key's values saved. */
  keys: unknown[];
}

export function fakeModels(held: Partial<FakeModels> = {}): FakeModels {
  return {
    secrets: [],
    refusals: [],
    list: [],
    choices: NOTHING_PICKED,
    limit: 20,
    used: 0,
    limits: [],
    breakdown: { by_use: [], by_space: [], by_model: [] },
    writes: [],
    keys: [],
    ...held,
  };
}

const levelOf = (used: number, amount: number) =>
  used >= amount ? "reached" : used >= amount * 0.8 ? "near" : "ok";

const written = (value: unknown) =>
  Response.json({ change_set_id: "c1", summary: "Changed it", value });

function keyAnswers(fake: FakeModels): Record<string, Answer> {
  return {
    "GET /api/secrets": () => Response.json(fake.secrets),
    "POST /api/models/key/fields": () =>
      Response.json({ path: "/api/secure-fields/models", seconds: 600 }),
    "POST /api/secure-fields/models": (_, { body }) => {
      fake.keys.push(body);
      fake.secrets = [secret("or", "OpenRouter key")];
      return Response.json(fake.secrets[0]);
    },
    "POST /api/models/key/test": () => {
      const error = fake.refusals.shift();
      if (error) return Response.json({ error, detail: "" }, { status: 422 });
      fake.list = MODELS;
      return Response.json({ change_set_id: null, value: fake.secrets[0] });
    },
  };
}

function limitAnswers(fake: FakeModels): Record<string, Answer> {
  const all = (): Limit[] => [
    {
      target: {},
      name: "everything",
      amount: fake.limit,
      used: fake.used,
      level: levelOf(fake.used, fake.limit),
    },
    ...fake.limits,
  ];
  return {
    "GET /api/costs/limits": () => Response.json(all()),
    "PUT /api/costs/limits": (_, { body }) => {
      fake.writes.push(["PUT /api/costs/limits", body]);
      const { target, amount } = body as { target: Limit["target"]; amount: number | null };
      if (!Object.keys(target).length) fake.limit = amount ?? 20;
      else {
        const same = (each: Limit) => JSON.stringify(each.target) === JSON.stringify(target);
        fake.limits = fake.limits.filter((each) => !same(each));
        if (amount !== null)
          fake.limits.push({ target, amount, name: "Set here", used: 0, level: "ok" });
      }
      return written(all());
    },
  };
}

export function modelAnswers(fake: FakeModels): Record<string, Answer> {
  return {
    ...keyAnswers(fake),
    ...limitAnswers(fake),
    "GET /api/models": () => Response.json(fake.list),
    "GET /api/models/speech": () => Response.json(SPEECH),
    "GET /api/models/embeddings": () => Response.json(EMBEDDINGS),
    "GET /api/models/voices": () => Response.json(VOICES),
    "GET /api/models/roles": () => Response.json(fake.choices),
    "PATCH /api/models/roles": (_, { body }) => {
      fake.writes.push(["PATCH /api/models/roles", body]);
      fake.choices = { ...fake.choices, ...(body as Partial<Choices>) };
      return written(fake.choices);
    },
    "PUT /api/models/roles/*": (url, { body }) => {
      fake.writes.push([`PUT ${url.pathname}`, body]);
      const role = url.pathname.split("/").at(-1);
      const { model: own, voice } = body as { model: string | null; voice?: string };
      const first = VOICES.find((each) => each.model === own)?.voices[0];
      const roles = fake.choices.roles.map((each) =>
        each.role === role ? { ...each, own, voice: voice ?? first ?? null } : each,
      );
      fake.choices = { ...fake.choices, roles };
      return written(fake.choices);
    },
    "GET /api/costs": () =>
      Response.json({
        month: "2026-12-01",
        used: fake.used,
        under_way: 0,
        limit: fake.limit,
        level: levelOf(fake.used, fake.limit),
      }),
    "GET /api/costs/breakdown": () =>
      Response.json({ month: "2026-12-01", total: fake.used, ...fake.breakdown }),
  };
}
