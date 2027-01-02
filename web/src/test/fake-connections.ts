// A stand-in for Jess's connected accounts and the Google beyond them: what is added, its codes, and what its tests find.
// Signing in at Google is the test's to do: `google.signsIn` is what the redirect would leave.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

const AT = "2026-12-24T08:00:00Z";
export const CLIENT_ID = "123456789012-abc123.apps.googleusercontent.com";
export const PERMISSIONS: Schemas["Permission"][] = [
  "calendars_list",
  "events_read",
  "jess_calendar",
  "own_events_write",
  "contacts_read",
  "drive_files",
];

type Connection = Schemas["ConnectionView"];

export function connection(id: string, more: Partial<Connection> = {}): Connection {
  return {
    id,
    provider: "google",
    kind: "personal",
    space_id: "p",
    name: "alex.example@gmail.com",
    health: "working",
    problem: null,
    broken_since: null,
    client_id: CLIENT_ID,
    project: "123456789012",
    granted: PERMISSIONS,
    missing: [],
    ends_at: null,
    last_read_at: AT,
    calendars: [
      { id: "c1", name: "Personal", color: "#0b8043", role: "owner", main: true, jess: false },
      { id: "c2", name: "Family", color: "#8e24aa", role: "writer", main: false, jess: false },
      { id: "c3", name: "Jess", color: "#7986cb", role: "owner", main: false, jess: true },
    ],
    mail: {
      choice: { on: false, send: false, organize: false, auto_reply: false },
      problem: null,
      can_send: null,
      last_read_at: null,
    },
    drive: { sees: "made", write: false, folders: [] },
    secrets: [],
    ...more,
  };
}

/** One added and never signed in to; with `clientId`, its codes are saved. */
export function unfinished(id: string, clientId: string | null, more: Partial<Connection> = {}) {
  const saved = { id: "app", kind: "oauth_client", saved_at: AT, missing_since: null };
  return connection(id, {
    name: "Google, personal account",
    health: "broken",
    problem: "not_signed_in",
    client_id: clientId,
    project: clientId && "123456789012",
    granted: [],
    last_read_at: null,
    calendars: [],
    secrets: clientId ? [saved as Schemas["SecretView"]] : [],
    ...more,
  });
}

/** Looking back a year in an account, a month of it read. */
export function lookingBack(
  id: string,
  more: Partial<Schemas["LookingBack"]> = {},
): Schemas["LookingBack"] {
  return {
    connection_id: id,
    back: "year",
    state: "looking",
    reached_at: "2026-11-24T08:00:00Z",
    until: "2025-12-24T08:00:00Z",
    emails: 210,
    people: 34,
    problem: null,
    ...more,
  };
}

export interface FakeConnections {
  connections: Connection[];
  /** What the next tests find: null for what works. */
  test: Pick<Schemas["TriedConnection"], "problem" | "contacts" | "mail">;
  /** What is wrong with Drive, but for the permissions missing. */
  driveProblem: Schemas["ProblemView"] | null;
  /** The folders Google finds, by id. */
  folders: Record<string, string>;
  setup: Schemas["JessCalendarSetup"];
  travel: Schemas["WriteCheck"];
  /** How far back each account looks for people, once you said. */
  lookingBack: Schemas["LookingBack"][];
  /** Why the next sign-in can't start. */
  refusal: string | null;
  writes: [string, unknown][];
}

export const WORKS: Schemas["WriteCheck"] = { state: "works", left: [] };

export function fakeConnections(held: Partial<FakeConnections> = {}): FakeConnections {
  return {
    connections: [],
    test: { problem: null, contacts: null, mail: null },
    driveProblem: null,
    folders: {},
    setup: { state: "made", calendar_id: "jess", candidates: [] },
    travel: WORKS,
    lookingBack: [],
    refusal: null,
    writes: [],
    ...held,
  };
}

const isSignedIn = ({ granted }: Connection) => granted.length > 0;

const written = (value: unknown) =>
  Response.json({ change_set_id: null, summary: "Changed it", value });

function drivePermissions({ sees, write }: Schemas["DriveChoice"]): Schemas["Permission"][] {
  if (sees === "made") return ["drive_files"];
  if (sees === "meet") return ["drive_files", "drive_meet"];
  return ["drive_files", write ? "drive_write" : "drive_read"];
}

/** As the API tries it: the permissions first, then Drive, then each folder. */
function triedDrive(fake: FakeConnections, account: Connection): Schemas["DriveTest"] {
  const { sees, folders } = account.drive;
  const permission = account.missing.find((each) => each.startsWith("drive_"));
  const problem = permission
    ? { problem: "permission_missing" as const, permission }
    : fake.driveProblem;
  const picked = sees === "folders" ? folders : [];
  return {
    problem,
    folders: picked.map((id) => {
      const name = problem ? null : (fake.folders[id] ?? null);
      return { id, name, files: name === null ? null : 23, more: false };
    }),
  };
}

export function connectionAnswers(fake: FakeConnections): Record<string, Answer> {
  const recorded =
    (answer: (id: string, body: unknown) => Response): Answer =>
    (url, sent) => {
      fake.writes.push([`${sent.method} ${url.pathname}`, sent.body]);
      return answer(url.pathname.split("/")[3] ?? "", sent.body);
    };
  const change = (id: string, more: Partial<Connection>) => {
    fake.connections = fake.connections.map((each) =>
      each.id === id ? { ...each, ...more } : each,
    );
    return fake.connections.find((each) => each.id === id);
  };
  return {
    "GET /api/agents": () => Response.json([]),
    "GET /api/connections": () => Response.json(fake.connections),
    "GET /api/mcp/servers": () => Response.json([]),
    "GET /api/calendar/ahead": () =>
      Response.json(fake.connections.map(({ id }) => ({ connection_id: id, events: 212 }))),
    "POST /api/connections": recorded((_, body) => {
      const added = unfinished("new", null, body as Partial<Connection>);
      fake.connections = [...fake.connections, added];
      return written(added);
    }),
    "PATCH /api/connections/*": recorded((id, body) =>
      written(change(id, { ...(body as Partial<Connection>), client_id: null, secrets: [] })),
    ),
    "PUT /api/connections/*/mail": recorded((id, body) => {
      const choice = body as Schemas["MailChoice"];
      const now = fake.connections.find((each) => each.id === id);
      if (!now) return Response.json({ error: "not_found" }, { status: 404 });
      const needs: Schemas["Permission"][] = [
        ...(choice.on ? (["mail_read", "mail_labels", "mail_drafts"] as const) : []),
        ...(choice.send ? (["mail_send"] as const) : []),
        ...(choice.organize ? (["mail_organize"] as const) : []),
        ...(choice.auto_reply ? (["mail_auto_reply"] as const) : []),
      ];
      const missing = isSignedIn(now) ? needs.filter((each) => !now.granted.includes(each)) : [];
      return written(change(id, { missing, mail: { ...now.mail, choice } }));
    }),
    "PUT /api/connections/*/drive": recorded((id, body) => {
      const drive = body as Schemas["DriveChoice"];
      const now = fake.connections.find((each) => each.id === id);
      if (!now) return Response.json({ error: "not_found" }, { status: 404 });
      const missing = drivePermissions(drive).filter((each) => !now.granted.includes(each));
      return written(change(id, { missing, drive }));
    }),
    "GET /api/connections/*/drive": (url) => {
      const account = fake.connections.find(({ id }) => id === url.pathname.split("/")[3]);
      return account
        ? Response.json(triedDrive(fake, account))
        : Response.json({ error: "not_found" }, { status: 404 });
    },
    "GET /api/people/looking-back": () => Response.json(fake.lookingBack),
    "PUT /api/connections/*/people": recorded((id, body) => {
      const { back } = body as Schemas["HowFarBack"];
      const others = fake.lookingBack.filter((each) => each.connection_id !== id);
      fake.lookingBack = [...others, lookingBack(id, { back })];
      return written(null);
    }),
    "DELETE /api/connections/*": recorded(() => {
      fake.connections = [];
      return written({ held_jess_calendar: true, asks_where: true });
    }),
    "POST /api/connections/*/client/fields": recorded(() =>
      Response.json({ path: "/api/secure-fields/google", seconds: 600 }),
    ),
    "POST /api/secure-fields/google": recorded(() => Response.json({ id: "app" })),
    "POST /api/connections/*/sign-in": recorded(() =>
      fake.refusal
        ? Response.json({ error: "sign_in_failed", refusal: fake.refusal }, { status: 409 })
        : Response.json({ address: "https://accounts.google.com/sign-in", seconds: 600 }),
    ),
    "POST /api/connections/*/test": recorded((id) => {
      const account = fake.connections.find((each) => each.id === id);
      return written({ connection: account, ...fake.test });
    }),
    "POST /api/connections/*/jess-calendar": recorded((_, body) => {
      const { use, make_new } = body as Schemas["YourAnswer"];
      if (use ?? make_new)
        fake.setup = { state: "ready", calendar_id: use ?? "new", candidates: [] };
      return written(fake.setup);
    }),
    "POST /api/connections/*/test-writes": recorded(() =>
      written({ jess_calendar: WORKS, travel: fake.travel }),
    ),
  };
}
