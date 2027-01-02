import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { renderAt } from "@/test/app";
import { type FakeConnections, connection, fakeConnections } from "@/test/fake-connections";
import { fakeSettings, type Held, secret, space } from "@/test/fake-settings";
import { type Answer, fakeEventSource } from "@/test/fakes";

vi.mock("@/lib/leaving", async (original) => ({
  ...(await original<typeof import("@/lib/leaving")>()),
  leaveFor: vi.fn(),
}));

const GOOGLE = "https://accounts.google.com/sign-in";
const SPACES = [space("w", "Work"), space("p", "Personal")];
const PAGE = "/settings/connections";
const press = (name: RegExp | string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const account = (more: Partial<Schemas["ConnectionView"]> = {}) =>
  connection("home", { name: "robin@home.example", ...more });
/** Settings with these accounts. Returns what was asked of them. */
function fakeAccounts(
  connections: FakeConnections["connections"],
  more: Record<string, Answer> = {},
  held: Partial<Held> = {},
): FakeConnections {
  const google = fakeConnections({ connections });
  fakeSettings({ spaces: SPACES, ...held }, google, more);
  return google;
}
const failing = (problem: Schemas["Problem"]) =>
  account({ health: "broken", problem, broken_since: "2026-12-02T08:12:00Z" });
const written = (value: unknown) => Response.json({ change_set_id: null, summary: null, value });

beforeEach(() => {
  fakeEventSource();
  vi.mocked(leaveFor).mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("lists the accounts by space with how each is, and opens one from its secret", async () => {
  const work = account({ id: "work", kind: "work", space_id: "w", name: "robin@work.example" });
  const token = { ...secret("t", "Google, personal account", false), connection: "google:home" };
  const home = { ...failing("sign_in_ended"), missing: ["contacts_read" as const] };
  fakeAccounts([home, work], {}, { secrets: [token] });
  renderAt(`${PAGE}?open=t&replace=true`);

  const pane = await screen.findByRole("region", { name: "Google, personal account" });
  expect(pane).toHaveTextContent("robin@home.example");
  expect(pane).toHaveTextContent("For everything in Personal. Failed since");
  expect(pane).toHaveTextContent("Mine, for your planned tasks");
  expect(pane).toHaveTextContent(
    "ContactsThat box was left unticked when you signed inNot allowed",
  );
  expect(
    within(screen.getByRole("region", { name: "Work" })).getByRole("button"),
  ).toHaveTextContent("Google, work accountWorking");
  expect(screen.queryByLabelText(/^New /)).toBeNull();
});

const refusal = () =>
  Response.json({ error: "sign_in_failed", refusal: "client_refused" }, { status: 409 });
const tried = (problem: string | null) => () =>
  written({ connection: account(), problem: problem && { problem } });
const GUIDE = "Google shows the secret only once";

it.each<[Schemas["Problem"], Record<string, Answer>, string]>([
  ["sign_in_ended", {}, GOOGLE],
  ["sign_in_ended", { "POST /api/connections/*/sign-in": refusal }, GUIDE],
  ["client_refused", {}, GUIDE],
  ["unreachable", { "POST /api/connections/*/test": tried(null) }, "I'm reading it again"],
  ["unreachable", { "POST /api/connections/*/test": tried("unreachable") }, "nothing changed"],
  ["unreachable", { "POST /api/connections/*/test": tried("sign_in_ended") }, GOOGLE],
])("reconnects after %s (%#)", async (problem, more, ends) => {
  fakeAccounts([failing(problem)], more);
  renderAt(`${PAGE}?open=home`);
  fireEvent.click(await screen.findByRole("button", { name: "Reconnect" }));

  if (ends === GOOGLE)
    await waitFor(() => {
      expect(leaveFor).toHaveBeenCalledWith(GOOGLE, null);
    });
  else expect(await screen.findByText(new RegExp(ends))).toBeInTheDocument();
  expect(leaveFor).toHaveBeenCalledTimes(ends === GOOGLE ? 1 : 0);
});

it("says that another account signed in, on the pane of the one it was for", async () => {
  fakeAccounts([failing("sign_in_ended")]);
  renderAt(`${PAGE}?sign_in=other_account&connection=home`);

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "You signed in with another account, so nothing changed. This one is robin@home.example.",
  );
  expect(screen.getByRole("button", { name: "Reconnect" })).toBeInTheDocument();
});

it("saves the app's new codes through a secure field, then goes to Google", async () => {
  const google = fakeAccounts([failing("client_refused")]);
  renderAt(`${PAGE}?sign_in=client_refused&connection=home`);
  const id = "123456789012-abc123.apps.googleusercontent.com";
  fireEvent.change(await screen.findByLabelText("Client ID"), { target: { value: id } });
  const code = screen.getByLabelText<HTMLInputElement>("Client secret");
  fireEvent.change(code, { target: { value: " invented-secret\n" } });
  press("Sign in at Google");

  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith(GOOGLE, null);
  });
  expect(google.writes).toEqual([
    [
      "PUT /api/connections/home/mail",
      { on: false, send: false, organize: false, auto_reply: false },
    ],
    ["POST /api/connections/home/client/fields", undefined],
    ["POST /api/secure-fields/google", { client_id: id, client_secret: "invented-secret" }],
    ["POST /api/connections/home/sign-in", undefined],
  ]);
  expect(code.value).toBe("");
});

const caughtUp = (more: Partial<Schemas["CaughtUp"]>) => ({
  connection: account(),
  problem: null,
  jess_calendar: { state: "ready", candidates: [] },
  changed: 4,
  unread: [],
  waits_for: [],
  ...more,
});

it("says once what became of an account signed in to again", async () => {
  const catchUp = vi.fn(() => written(caughtUp({})));
  fakeAccounts([account()], { "POST /api/connections/*/catch-up": catchUp });
  renderAt(`${PAGE}?reconnected=home`);

  const works = await screen.findByRole("heading", { name: "It works again" });
  const page = works.closest(".page");
  expect(page).toHaveTextContent("I found the Jess calendar");
  expect(page).toHaveTextContent("4 events changed while I was away");
  expect(page).toHaveTextContent("I can plan again");
  press("Done");
  expect(await screen.findByRole("region", { name: "Keys and logins" })).toBeInTheDocument();
  expect(catchUp).toHaveBeenCalledOnce();
});

it("asks which calendar is Jess's when only you know, and doesn't plan before", async () => {
  const ask = {
    state: "ask" as const,
    candidates: [{ calendar_id: "g1", name: "Jess", why: "name" as const }],
  };
  const answered = vi.fn();
  fakeAccounts([account()], {
    "POST /api/connections/*/catch-up": () => written(caughtUp({ jess_calendar: ask })),
    "POST /api/connections/*/jess-calendar": (_, { body }) => {
      answered(body);
      return written({ state: "ready", candidates: [] });
    },
  });
  renderAt(`${PAGE}?reconnected=home`);

  expect(await screen.findByText("I wait for my calendar")).toBeInTheDocument();
  press(/^Use this one/);
  expect(await screen.findByText("I can plan again")).toBeInTheDocument();
  expect(answered).toHaveBeenCalledWith({ use: "g1", make_new: false });
});

it("says what still stops an account signed in to again, and the way on", async () => {
  const problem = { problem: "api_switched_off" as const };
  fakeAccounts([account()], {
    "POST /api/connections/*/catch-up": () => written(caughtUp({ problem })),
  });
  renderAt(`${PAGE}?reconnected=home`);

  expect(await screen.findByText("Calendars are switched off in its Google app.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  expect(screen.queryByText("I can plan again")).toBeNull();
});

it("removes an account only once confirmed, with no Undo, and says what the Inbox asks", async () => {
  const jess = fakeAccounts([account()]);
  renderAt(`${PAGE}?open=home`);

  fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
  expect(await screen.findByText("The Jess calendar stays in Google")).toBeInTheDocument();
  expect(jess.writes).toEqual([]);
  press("Remove it");

  expect(await screen.findByText(/Your Inbox asks where the new Jess calendar/)).toBeVisible();
  expect(jess.writes).toEqual([["DELETE /api/connections/home", undefined]]);
  expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
  await waitFor(() => {
    expect(screen.queryByRole("region", { name: "Google, personal account" })).toBeNull();
  });
});

it("tests an account whose way back from Google was the onboarding's, there", async () => {
  sessionStorage.setItem("jess-sign-in-from", "/setup/calendar");
  fakeAccounts([account()], {
    "GET /api/onboarding": () => Response.json({ passed: [], finished_at: null }),
  });
  const { router } = renderAt(`${PAGE}?reconnected=home`);

  await waitFor(() => {
    expect(router.state.location.href).toBe("/setup/calendar?connected=home");
  });
});
