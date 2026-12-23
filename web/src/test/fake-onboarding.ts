// A stand-in for Jess in the onboarding's tests: signing in with a setup code, the settings, spaces and labels the
// steps write, the onboarding's progress, an empty Inbox, and every write it was sent, by "METHOD /path".

import { vi } from "vitest";

import type { Schemas } from "@/api/client";
import { serve } from "@/test/fakes";
import { kit, kitAnswers } from "@/test/fake-kit";
import { label, space } from "@/test/fake-settings";

export interface Jess {
  signedIn: boolean;
  settings: Partial<Schemas["SettingsView"]>;
  spaces: Schemas["SpaceListed"][];
  labels: Schemas["LabelListed"][];
  progress: Schemas["OnboardingView"];
  kit: Schemas["RecoveryKit"] | null;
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
    "POST /api/onboarding/finish": (_: URL, sent: { body: unknown }) => {
      record("POST /api/onboarding/finish", sent.body);
      jess.progress = { ...jess.progress, finished_at: "2026-12-20T10:00:00Z" };
      return written(jess.progress);
    },
    "POST /api/onboarding/news": (_: URL, sent: { body: unknown }) => {
      record("POST /api/onboarding/news", sent.body);
      return written(0);
    },
  };
}

export function fakeOnboarding(held: Partial<Jess> = {}): Jess {
  const jess: Jess = {
    signedIn: true,
    settings: { shortcuts: {}, keys_shown: true },
    spaces: [],
    labels: [],
    progress: { finished_at: null, marks: {} },
    kit: kit(),
    writes: [],
    ...held,
  };
  devicePasskey();
  serve({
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
    "GET /api/settings": () => Response.json(jess.settings),
    "GET /api/spaces": () => Response.json(jess.spaces),
    "GET /api/labels": () => Response.json(jess.labels),
    "GET /api/onboarding": () => Response.json(jess.progress),
    "GET /api/decisions": () => Response.json({ today: [], this_week: [], no_rush: [] }),
    ...writesOf(jess),
    ...kitAnswers(jess, (code) => jess.writes.push(["POST /api/recovery-kit/check", code])),
  });
  return jess;
}
