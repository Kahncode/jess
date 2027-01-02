// The mail of a Google account (features §4b, §14, D141): chosen in the guide, tested after the sign-in, and changed on a
// connected account, in Settings or from the card an account connected before gets.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { SETUP_STEPS } from "@/routes/setup/steps";
import { renderAt } from "@/test/app";
import {
  CLIENT_ID,
  connection,
  type FakeConnections,
  fakeConnections,
  PERMISSIONS,
} from "@/test/fake-connections";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { fakeSettings, space } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";

vi.mock("@/lib/leaving", async (original) => ({
  ...(await original<typeof import("@/lib/leaving")>()),
  leaveFor: vi.fn(),
}));

const GOOGLE = "https://accounts.google.com/sign-in";
const SPACES = [space("w", "Work"), space("p", "Personal")];
const READS: Schemas["Permission"][] = [...PERMISSIONS, "mail_read", "mail_labels", "mail_drafts"];

beforeEach(() => {
  fakeEventSource();
  vi.mocked(leaveFor).mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function openSettings(address: string, held: Partial<FakeConnections> = {}) {
  const google = fakeConnections(held);
  fakeSettings({ spaces: SPACES }, google);
  renderAt(`/settings/connections${address}`);
  return google;
}

const toggle = async (name: string) => {
  fireEvent.click(await screen.findByRole("switch", { name }));
};

function withMail(
  choice: Partial<Schemas["MailChoice"]>,
  more: Partial<Schemas["ConnectionView"]> = {},
  can_send: Schemas["CanSend"] = "no",
) {
  const mail = {
    choice: { on: true, send: false, organize: false, auto_reply: false, ...choice },
    can_send,
  };
  return connection("a", { granted: READS, mail, ...more });
}

it("asks for nothing of the mail once it is left out", async () => {
  const google = openSettings("?open=google");
  expect(await screen.findByRole("link", { name: "Gmail API" })).toBeInTheDocument();
  await toggle("Send");
  await toggle("Use mail in this account");

  expect(screen.queryByRole("switch", { name: "Send" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Gmail API" })).toBeNull();
  fireEvent.input(screen.getByLabelText("Client ID"), { target: { value: CLIENT_ID } });
  fireEvent.input(screen.getByLabelText("Client secret"), { target: { value: "invented" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in at Google" }));

  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith(GOOGLE, null);
  });
  expect(google.writes[1]).toEqual([
    "PUT /api/connections/new/mail",
    { on: false, send: false, organize: false, auto_reply: false },
  ]);
});

const missing = (permission: Schemas["Permission"]): Schemas["ProblemView"] => ({
  problem: "permission_missing",
  permission,
});

it.each<[string, Schemas["ConnectionView"], Schemas["ProblemView"] | null, string, string[]]>([
  [
    "all of it",
    withMail({}),
    null,
    "It works",
    ["I can read your mail and write drafts", "You left it off. I tried, and Google refused"],
  ],
  [
    "each permission left unticked, not only the first",
    withMail(
      { send: true, organize: true, auto_reply: true },
      { missing: ["mail_drafts", "mail_send", "mail_organize", "mail_auto_reply"] },
    ),
    missing("mail_drafts"),
    "Four things are missing",
    [
      "I can read your mail",
      "I can't write drafts",
      "I can't send mail",
      "I can't label or archive",
      "I can't turn on automatic replies",
    ],
  ],
  [
    "Gmail switched off",
    withMail({}, {}, "not_verified"),
    { problem: "api_switched_off", api: "mail", project: "123456789012" },
    "One thing is missing",
    ["Mail is off in your Google app"],
  ],
  [
    "a sign-in that could send, though sending is off",
    withMail({}, { granted: [...READS, "mail_send"] }, "yes"),
    null,
    "It works",
    ["Google would let me send mail"],
  ],
])("says of the mail: %s", async (_, account, problem, title, texts) => {
  const mail = { problem, can_send: account.mail.can_send ?? "no" };
  openSettings("?connected=a", {
    connections: [account],
    test: { problem: null, contacts: null, mail },
  });

  expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  for (const text of texts) expect(screen.getByText(text)).toBeInTheDocument();
  const signsIn = account.missing.length > 0 || account.mail.can_send === "yes";
  expect(screen.queryAllByRole("button", { name: "Sign in again" })).toHaveLength(signsIn ? 1 : 0);
});

it("opens Google for what is turned on, unless it is allowed already, and never to turn off", async () => {
  const google = openSettings("?open=a", {
    connections: [withMail({}, { granted: [...READS, "mail_organize"] })],
  });

  await toggle("Label and archive");
  await waitFor(() => {
    expect(screen.getByRole("switch", { name: "Label and archive" })).toBeChecked();
  });
  await toggle("Label and archive");
  await waitFor(() => {
    expect(screen.getByRole("switch", { name: "Label and archive" })).not.toBeChecked();
  });
  expect(leaveFor).not.toHaveBeenCalled();

  await toggle("Send");
  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith(GOOGLE, null);
  });
  expect(google.writes.slice(-2)).toEqual([
    ["PUT /api/connections/a/mail", { on: true, send: true, organize: false, auto_reply: false }],
    ["POST /api/connections/a/sign-in", undefined],
  ]);
  expect(screen.getByText(/^Google hasn't allowed it yet/)).toBeInTheDocument();
});

it("says on the account that Google would let it send, until signed in again", async () => {
  openSettings("?open=a", {
    connections: [withMail({}, { granted: [...READS, "mail_send"] }, "yes")],
  });

  const pane = await screen.findByRole("region", { name: "Google, personal account" });
  expect(pane).toHaveTextContent("Off, so I never send, though Google would let me");
  fireEvent.click(within(pane).getByRole("button", { name: "Sign in again" }));
  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith(GOOGLE, null);
  });
});

it("advises no sign-in on the account when another permission is what lets it send", async () => {
  openSettings("?open=a", { connections: [withMail({}, {}, "yes")] });

  const pane = await screen.findByRole("region", { name: "Google, personal account" });
  expect(pane).toHaveTextContent("Google counts it in what you allowed");
  expect(pane).not.toHaveTextContent("Sign in again");
});

const finished = (marks: Record<string, "met" | "skipped"> = {}) => ({
  spaces: SPACES,
  progress: {
    finished_at: "2026-12-01T10:00:00Z",
    marks: { ...Object.fromEntries(SETUP_STEPS.map(({ id }) => [id, "met" as const])), ...marks },
  },
});

it.each<[string, Schemas["ConnectionView"][], Record<string, "skipped">, string[]]>([
  ["an account connected before", [connection("a")], {}, ["trust", "feature:mail"]],
  ["no account", [], {}, ["trust"]],
  ["an account with its mail", [withMail({})], {}, ["trust"]],
  ["a card skipped for now", [connection("a")], { "feature:mail": "skipped" }, ["trust"]],
])("suggests mail once, with %s", async (_, connections, marks, suggested) => {
  const held = finished(marks);
  // Another step you never met, so there is always something to send
  delete held.progress.marks.trust;
  const jess = fakeOnboarding(held, fakeConnections({ connections }));
  renderAt("/today");

  await waitFor(() => {
    expect(jess.writes).toHaveLength(1);
  });
  const [path, body] = jess.writes[0] ?? [];
  expect(path).toBe("POST /api/onboarding/news");
  expect((body as { news: { key: string }[] }).news.map(({ key }) => key)).toEqual(suggested);
});

it("turns mail on from the card's step, and comes back there from Google", async () => {
  const google = fakeConnections({ connections: [connection("a")] });
  fakeOnboarding(finished(), google);
  renderAt("/setup/calendar?then=%2Finbox");
  await toggle("Use mail in this account");

  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith(GOOGLE, "/setup/calendar?then=%2Finbox");
  });
  expect(google.writes[0]).toEqual([
    "PUT /api/connections/a/mail",
    { on: true, send: false, organize: false, auto_reply: true },
  ]);
});
