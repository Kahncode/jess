// A stand-in for Jess in the onboarding's tests: signing in with a setup code, the settings, spaces and labels the
// steps write, the onboarding's progress, an empty Inbox, and every write it was sent, by "METHOD /path".

import { vi } from "vitest";

import type { Schemas } from "@/api/client";
import { connectionAnswers, type FakeConnections, fakeConnections } from "@/test/fake-connections";
import { type Answer, serve } from "@/test/fakes";
import { backups, bucket } from "@/test/fake-backups";
import { type FakeHomeRoute, fakeHomeRoute, homeRouteAnswers } from "@/test/fake-home-route";
import { kit, kitAnswers } from "@/test/fake-kit";
import { type FakeModels, fakeModels, modelAnswers } from "@/test/fake-models";
import { runningRun } from "@/test/fake-plan";
import { fakeSchedule, scheduleAnswers } from "@/test/fake-schedule";
import { label, secret, space } from "@/test/fake-settings";

export interface Jess {
  signedIn: boolean;
  settings: Partial<Schemas["SettingsView"]>;
  spaces: Schemas["SpaceListed"][];
  labels: Schemas["LabelListed"][];
  progress: Schemas["OnboardingView"];
  kit: Schemas["RecoveryKit"] | null;
  backups: Schemas["BackupsView"];
  secrets: Schemas["SecretView"][];
  /** What the next tests of a bucket find; none left: it passes. */
  tests: Schemas["BucketTest"][];
  /** What the next test signs of the heartbeat find; none left: both arrive. */
  signs: Schemas["HeartbeatTest"][];
  /** Whether there is a plan in the calendar, and how each run to come ends; none left: there is no calendar. */
  planned: boolean;
  runs: Schemas["PlanRunView"][];
  models: FakeModels;
  home: FakeHomeRoute;
  /** The routines this release has, and how each is seen in Automations. */
  routines: Schemas["RoutineListed"][];
  automations: Schemas["AutomationView"][];
  /** Whether this device gets notifications. */
  notified: boolean;
  writes: [string, unknown][];
}

const written = (value: unknown = null) =>
  Response.json({ change_set_id: "c1", summary: "Done", value });

// The device's passkey, as `navigator.credentials.create` gives it
function devicePasskey() {
  const credential = {
    id: "AQ",
    rawId: new Uint8Array([1]).buffer,
    type: "public-key",
    authenticatorAttachment: "platform",
    getClientExtensionResults: () => ({}),
    response: {
      clientDataJSON: new ArrayBuffer(1),
      attestationObject: new ArrayBuffer(1),
      getTransports: () => ["internal"],
    },
  };
  Object.defineProperty(navigator, "credentials", {
    configurable: true,
    value: { create: vi.fn(() => Promise.resolve(credential as unknown as Credential)) },
  });
}

function writesOf(jess: Jess) {
  const record = (key: string, body: unknown) => {
    jess.writes.push([key, body]);
  };
  return {
    "PATCH /api/settings": (_: URL, sent: { body: unknown }) => {
      record("PATCH /api/settings", sent.body);
      jess.settings = { ...jess.settings, ...(sent.body as object) };
      return written(jess.settings);
    },
    "PUT /api/onboarding/help": (_: URL, sent: { body: unknown }) => {
      record("PUT /api/onboarding/help", sent.body);
      const chosen = sent.body as { spaces: string[]; labels: string[] };
      jess.spaces = chosen.spaces.map((name, i) => space(`s${String(i)}`, name));
      jess.labels = chosen.labels.map((name, i) => label(`l${String(i)}`, name, 0));
      return written();
    },
    "POST /api/onboarding/skip": (_: URL, sent: { body: unknown }) => {
      record("POST /api/onboarding/skip", sent.body);
      const { key } = sent.body as { key: string };
      jess.progress = { ...jess.progress, marks: { ...jess.progress.marks, [key]: "skipped" } };
      return written(jess.progress);
    },
    "POST /api/onboarding/confirm": (_: URL, sent: { body: unknown }) => {
      record("POST /api/onboarding/confirm", sent.body);
      const { key } = sent.body as { key: string };
      jess.progress = { ...jess.progress, marks: { ...jess.progress.marks, [key]: "confirmed" } };
      return written(jess.progress);
    },
    "POST /api/routines/keep-shipped": (_: URL, sent: { body: unknown }) => {
      record("POST /api/routines/keep-shipped", sent.body);
      const marks = { ...jess.progress.marks, routines: "confirmed" as const };
      jess.progress = { ...jess.progress, marks };
      return written(jess.progress);
    },
    "POST /api/onboarding/finish": (_: URL, sent: { body: unknown }) => {
      record("POST /api/onboarding/finish", sent.body);
      const { keys } = sent.body as { keys: string[] };
      const marks = Object.fromEntries(keys.map((key) => [key, "met" as const]));
      jess.progress = {
        finished_at: "2026-12-20T10:00:00Z",
        marks: { ...marks, ...jess.progress.marks },
      };
      return written(jess.progress);
    },
    "POST /api/onboarding/news": (_: URL, sent: { body: unknown }) => {
      record("POST /api/onboarding/news", sent.body);
      return written(0);
    },
  };
}

/** The bucket's secure field: a value that passes its test is saved, and makes a new version of the kit. */
function bucketAnswers(jess: Jess): Record<string, Answer> {
  return {
    "POST /api/backups/bucket/fields": () =>
      Response.json({ path: "/api/secure-fields/once", seconds: 600 }),
    "POST /api/secure-fields/once": (_, sent) => {
      jess.writes.push(["POST /api/secure-fields/once", sent.body]);
      const test = jess.tests.shift();
      if (test)
        return Response.json({ error: "bucket_refused", detail: "", test }, { status: 422 });
      const { address, name } = sent.body as { address: string; name: string };
      jess.backups = { ...jess.backups, bucket: bucket({ address, name, copied_at: null }) };
      jess.secrets = [{ ...secret("b", "Backup bucket key"), kind: "bucket_key" }];
      jess.kit = kit({ version: (jess.kit?.version ?? 0) + 1 });
      return Response.json(jess.secrets[0]);
    },
  };
}

/** The first plan: each press starts the next run, which has ended by the time it is asked about. */
function firstPlanAnswers(jess: Jess): Record<string, Answer> {
  const ended = new Map<string, Schemas["PlanRunView"]>();
  const start: Answer = (url) => {
    const run = jess.runs.shift();
    if (!run) return Response.json({ error: "no_jess_calendar", detail: "" }, { status: 409 });
    jess.writes.push([`POST ${url.pathname}`, null]);
    ended.set(run.id, run);
    return Response.json(runningRun({ id: run.id, kind: "preview" }), { status: 202 });
  };
  return {
    "GET /api/plan/first": () => Response.json({ kept: jess.planned }),
    "POST /api/plan/first": start,
    "POST /api/plan/first/*/keep": start,
    "GET /api/plan/runs/*": (url) => {
      const run = ended.get(url.pathname.split("/").at(-1) ?? "");
      jess.planned ||= run?.kind === "replan" && run.status === "planned";
      return Response.json(run);
    },
  };
}

/** The heartbeat's two addresses are saved once a test sign reached each. */
function heartbeatAnswers(jess: Jess): Record<string, Answer> {
  return {
    "PUT /api/backups/heartbeat": (_, sent) => {
      jess.writes.push(["PUT /api/backups/heartbeat", sent.body]);
      const test = jess.signs.shift();
      if (test)
        return Response.json({ error: "heartbeat_refused", detail: "", test }, { status: 422 });
      const at = new Date().toISOString();
      const heartbeat = {
        addresses: sent.body as Schemas["Heartbeat"],
        alive_at: at,
        backups_at: at,
      };
      jess.backups = { ...jess.backups, heartbeat };
      return written();
    },
  };
}

export function fakeOnboarding(
  held: Partial<Jess> = {},
  connections: FakeConnections = fakeConnections(),
): Jess {
  const jess: Jess = {
    signedIn: true,
    settings: { shortcuts: {}, keys_shown: true },
    spaces: [],
    labels: [],
    progress: { finished_at: null, marks: {} },
    kit: kit(),
    backups: backups(),
    secrets: [],
    tests: [],
    signs: [],
    planned: false,
    runs: [],
    models: fakeModels(),
    home: fakeHomeRoute(),
    routines: [],
    automations: [],
    notified: false,
    writes: [],
    ...held,
  };
  devicePasskey();
  serve({
    ...connectionAnswers(connections),
    "GET /api/session": () =>
      jess.signedIn
        ? Response.json({ id: "d1" })
        : Response.json({ error: "signed_out" }, { status: 401 }),
    // Fresh until a setup code made the user: this fake's Jess always has its user once signed in
    "GET /api/setup": () => Response.json({ fresh: !jess.signedIn }),
    "POST /api/setup/options": () =>
      Response.json({
        challenge_id: "c1",
        options: { challenge: "AQID", user: { id: "amVzcw", name: "jess", displayName: "Jess" } },
      }),
    "POST /api/setup": () => {
      jess.signedIn = true;
      return Response.json({});
    },
    ...scheduleAnswers(fakeSchedule()),
    "GET /api/backups": () => Response.json(jess.backups),
    ...modelAnswers(jess.models),
    ...homeRouteAnswers(jess.home),
    "GET /api/secrets": () => Response.json([...jess.secrets, ...jess.models.secrets]),
    ...bucketAnswers(jess),
    ...heartbeatAnswers(jess),
    ...firstPlanAnswers(jess),
    "GET /api/settings": () => Response.json(jess.settings),
    "GET /api/spaces": () => Response.json(jess.spaces),
    "GET /api/labels": () => Response.json(jess.labels),
    "GET /api/onboarding": () => Response.json(jess.progress),
    "GET /api/decisions": () => Response.json({ today: [], this_week: [], no_rush: [] }),
    "GET /api/routines": () => Response.json(jess.routines),
    "GET /api/automations": () => Response.json(jess.automations),
    "GET /api/push": () => Response.json({ key: "BA".padEnd(87, "A"), on: jess.notified }),
    "PUT /api/push/device": () => {
      jess.writes.push(["PUT /api/push/device", null]);
      jess.notified = true;
      return written();
    },
    ...writesOf(jess),
    ...kitAnswers(jess, (code) => jess.writes.push(["POST /api/recovery-kit/check", code])),
  });
  return jess;
}
