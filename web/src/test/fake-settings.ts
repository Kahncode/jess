// A stand-in for Jess in the settings pages' tests: the settings, spaces, labels, devices and passkeys it holds, and
// every write it was sent, by "METHOD /path?query".

import type { Schemas } from "@/api/client";
import { type Answer, serve } from "@/test/fakes";

const AT = "2026-12-02T08:00:00Z";
const EMPTY = { tasks: 0, projects: 0, goals: 0, objectives: 0, follow_ups: 0 };

export function space(id: string, name: string, tasks = 0): Schemas["SpaceListed"] {
  return { id, name, created_at: AT, holds: { ...EMPTY, tasks }, paused: null };
}

export function label(id: string, name: string, items: number): Schemas["LabelListed"] {
  return { id, name, items, state: "in_use", created_at: AT };
}

export function device(id: string, passkey: string, current = false): Schemas["DeviceView"] {
  const phone =
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile Safari/604.1";
  const laptop = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36";
  return {
    id,
    passkey_id: passkey,
    user_agent: current ? laptop : phone,
    created_at: AT,
    last_used_at: AT,
    current,
  };
}

export function passkey(id: string, multiDevice: boolean): Schemas["PasskeyView"] {
  return { id, aaguid: id, multi_device: multiDevice, created_at: AT, last_used_at: null };
}

export function secret(id: string, name: string, standalone = true): Schemas["SecretView"] {
  return {
    id,
    name,
    purpose: "For my models",
    kind: "api_key",
    connection: "openrouter",
    standalone,
    space_id: null,
    scopes: [],
    allowed_hosts: ["openrouter.ai"],
    get_again: "OpenRouter, Keys, Create key",
    created_at: AT,
    saved_at: AT,
    last_used_at: null,
    expires_at: null,
  };
}

export interface Held {
  settings: Partial<Schemas["SettingsView"]>;
  spaces: Schemas["SpaceListed"][];
  labels: Schemas["LabelListed"][];
  devices: Schemas["DeviceView"][];
  passkeys: Schemas["PasskeyView"][];
  secrets: Schemas["SecretView"][];
  /** "DELETE /api/spaces/w?move_to=p": what was written, in order, with its body. */
  writes: [string, unknown][];
}

const written = (value: unknown = null) =>
  Response.json({ change_set_id: "c1", summary: "Changed it", value });

export function fakeSettings(held: Partial<Held> = {}): Held {
  const state: Held = {
    settings: { shortcuts: {}, keys_shown: true, locale: navigator.language },
    spaces: [],
    labels: [],
    devices: [],
    passkeys: [],
    secrets: [],
    writes: [],
    ...held,
  };
  const write =
    (answer: (url: URL, body: unknown) => Response = () => written()): Answer =>
    (url, sent) => {
      state.writes.push([`${sent.method} ${url.pathname}${url.search}`, sent.body]);
      return answer(url, sent.body);
    };
  serve({
    "GET /api/session": () => Response.json({ id: "s1" }),
    "GET /api/settings": () => Response.json(state.settings),
    "PATCH /api/settings": write((_, body) => {
      state.settings = { ...state.settings, ...(body as object) };
      return written(state.settings);
    }),
    "GET /api/spaces": () => Response.json(state.spaces),
    "DELETE /api/spaces/*": write(),
    "GET /api/labels": () => Response.json(state.labels),
    "POST /api/labels/*/merge": write(),
    "GET /api/devices": () => Response.json(state.devices),
    "DELETE /api/devices/*": write(),
    "GET /api/passkeys": () => Response.json(state.passkeys),
    "DELETE /api/passkeys/*": write(),
    "GET /api/secrets": () => Response.json(state.secrets),
    "POST /api/secrets/*/fields": write(() =>
      Response.json({ path: "/api/secure-fields/once", seconds: 600 }),
    ),
    "POST /api/secure-fields/*": write(() => Response.json(state.secrets[0])),
    "DELETE /api/secrets/*": write(() => {
      state.secrets = [];
      return written();
    }),
  });
  return state;
}
