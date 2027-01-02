// Connecting a Google account, from Settings and from the onboarding: the guide, what its test finds, and each failure
// with its way out (features §18c, tech §5.1).

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import {
  CLIENT_ID,
  connection,
  type FakeConnections,
  fakeConnections,
  unfinished,
} from "@/test/fake-connections";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { fakeSettings, space } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";

const SECRET = "invented-client-secret-51c7";
const SPACES = [space("w", "Work"), space("p", "Personal")];

beforeEach(() => {
  fakeEventSource();
  sessionStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function openSettings(address: string, held: Partial<FakeConnections> = {}) {
  const google = fakeConnections(held);
  fakeSettings({ spaces: SPACES }, google);
  return { google, ...renderAt(`/settings/connections${address}`) };
}

const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

async function typeCodes() {
  fireEvent.input(await screen.findByLabelText("Client ID"), { target: { value: CLIENT_ID } });
  fireEvent.input(screen.getByLabelText("Client secret"), { target: { value: SECRET } });
}

const paths = ({ writes }: FakeConnections) => writes.map(([path]) => path);

it("connects a work account from Settings, its secret through the secure field alone", async () => {
  const { google, queryClient } = openSettings("");
  fireEvent.click(await screen.findByRole("button", { name: "Add a connection" }));
  fireEvent.click(await screen.findByRole("button", { name: /^GoogleCalendars/ }));
  fireEvent.click(await screen.findByRole("button", { name: /^A work or school account/ }));
  // The space follows the kind, until you choose one
  expect(screen.getByRole("button", { name: "Work" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText(`${location.origin}/oauth/google/callback`)).toBeInTheDocument();
  await typeCodes();
  // The app's project is known from its client ID
  expect(screen.getByRole("link", { name: "People API" })).toHaveAttribute(
    "href",
    "https://console.developers.google.com/apis/api/people.googleapis.com/overview?project=123456789012",
  );
  press("Sign in at Google");

  await waitFor(() => {
    expect(google.writes).toEqual([
      ["POST /api/connections", { provider: "google", kind: "work", space_id: "w" }],
      [
        "PUT /api/connections/new/mail",
        { on: true, send: false, organize: false, auto_reply: true },
      ],
      ["POST /api/connections/new/client/fields", undefined],
      ["POST /api/secure-fields/google", { client_id: CLIENT_ID, client_secret: SECRET }],
      ["POST /api/connections/new/sign-in", undefined],
    ]);
  });
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(SECRET);
  expect(document.documentElement.outerHTML).not.toContain(SECRET);
});

it("comes back to what is saved, and asks for new codes only for another kind of account", async () => {
  const { google } = openSettings("?open=a", {
    connections: [unfinished("a", CLIENT_ID)],
    refusal: "no_address",
  });

  expect(await screen.findByLabelText("Client ID")).toHaveValue(CLIENT_ID);
  expect(screen.getByRole("group", { name: "Client secret" })).toHaveTextContent("Saved");
  press("Sign in at Google");
  expect(await screen.findByRole("alert")).toHaveTextContent("I don't know my own address");
  expect(paths(google)).toEqual(["PUT /api/connections/a/mail", "POST /api/connections/a/sign-in"]);

  press(/^A work or school account/);
  await typeCodes();
  press("Sign in at Google");
  await waitFor(() => {
    expect(paths(google).slice(2, 5)).toEqual([
      "PATCH /api/connections/a",
      "PUT /api/connections/a/mail",
      "POST /api/connections/a/client/fields",
    ]);
  });
});

it("says what works, then the account is listed with its space and its health", async () => {
  openSettings("?connected=a", { connections: [connection("a")] });

  expect(await screen.findByRole("heading", { name: "It works" })).toBeInTheDocument();
  expect(await screen.findByText("2 calendars, 212 events in the next 12 months")).toBeVisible();
  expect(screen.getByText("Mine, for your planned tasks")).toBeInTheDocument();
  press("Done");

  const group = await screen.findByRole("region", { name: "Personal" });
  expect(within(group).getByRole("button")).toHaveTextContent("Google, personal accountWorking");
  expect(screen.getByRole("heading", { name: "What I may use" })).toBeInTheDocument();
});

const view = (
  problem: Schemas["Problem"],
  more: Partial<Schemas["ProblemView"]> = {},
): Schemas["ProblemView"] => ({ problem, ...more });

it.each<[string, Partial<FakeConnections>, string, string, string]>([
  [
    "an API switched off",
    {
      test: {
        problem: null,
        contacts: view("api_switched_off", { api: "contacts", project: "123456789012" }),
        mail: null,
      },
    },
    "One thing is missing",
    "Contacts are off in your Google app",
    "Test again",
  ],
  [
    "a permission left unticked",
    {
      travel: {
        state: "failed",
        left: [],
        problem: view("permission_missing", { permission: "own_events_write" }),
      },
    },
    "One thing is missing",
    "I can't add travel time",
    "Sign in again",
  ],
  [
    "both, of the calendars themselves",
    {
      test: {
        problem: view("api_switched_off", { api: "calendars", project: "123456789012" }),
        contacts: view("permission_missing", { permission: "contacts_read" }),
        mail: null,
      },
    },
    "Two things are missing",
    "Calendars are off in your Google app",
    "Sign in again",
  ],
])("names %s, with its fix", async (_, held, title, text, button) => {
  const { google } = openSettings("?connected=a", { ...held, connections: [connection("a")] });

  expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  expect(screen.getByText(text)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: button })).toBeInTheDocument();

  // Fixed at Google, then tested again
  google.test = { problem: null, contacts: null, mail: null };
  google.travel = { state: "works", left: [] };
  press("Test again");
  expect(await screen.findByRole("heading", { name: "It works" })).toBeInTheDocument();
});

it.each([
  ["sign_in_cancelled", /You stopped the sign-in at Google/, "Saved"],
  ["client_refused", /Google doesn't accept these two codes/, null],
])("comes back to the guide after %s, with why", async (refusal, words, saved) => {
  openSettings(`?sign_in=${refusal}&connection=a`, { connections: [unfinished("a", CLIENT_ID)] });

  expect(await screen.findByRole("alert")).toHaveTextContent(words);
  if (saved) expect(screen.getByRole("group", { name: "Client secret" })).toHaveTextContent(saved);
  // Refused codes are asked for again
  else expect(screen.getByLabelText("Client secret")).toHaveValue("");
});

it("gives the message for your admin, with the app to allow, then tries again", async () => {
  const { google } = openSettings("?sign_in=refused_by_organization&connection=a", {
    connections: [unfinished("a", CLIENT_ID, { kind: "work", space_id: "w" })],
  });

  await screen.findByRole("heading", { name: "Your organization doesn't allow it yet" });
  expect(screen.getByText(/App access control/)).toHaveTextContent(CLIENT_ID);
  expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
  press("Try again");
  await waitFor(() => {
    expect(paths(google)).toEqual(["POST /api/connections/a/sign-in"]);
  });
});

it("asks which calendar is its own before it uses one", async () => {
  const { google } = openSettings("?connected=a", {
    connections: [connection("a")],
    setup: { state: "ask", candidates: [{ calendar_id: "named", name: "Jess", why: "name" }] },
  });

  await screen.findByRole("heading", { name: "Is this my calendar?" });
  expect(screen.queryByText(/I can write to the/)).toBeNull();
  press("Use it: Jess");

  expect(await screen.findByText("I found it, added an event and removed it")).toBeInTheDocument();
  expect(google.writes).toContainEqual([
    "POST /api/connections/a/jess-calendar",
    { use: "named", make_new: false },
  ]);
});

it("connects from the onboarding, comes back to it from Google, and goes on", async () => {
  const google = fakeConnections();
  fakeOnboarding({ spaces: SPACES }, google);
  const { unmount } = renderAt("/setup/calendar?then=%2Fsettings%2Fyou");
  fireEvent.click(await screen.findByRole("button", { name: "Connect Google" }));
  await typeCodes();
  press("Sign in at Google");
  await waitFor(() => {
    expect(paths(google)).toContain("POST /api/connections/new/sign-in");
  });
  expect(google.writes[0]?.[1]).toMatchObject({ kind: "personal", space_id: "p" });
  unmount();

  // Google sends the browser to Settings, always
  google.connections = [connection("new")];
  const { router } = renderAt("/settings/connections?connected=new");

  expect(await screen.findByRole("heading", { name: "Your calendars are in" })).toBeInTheDocument();
  expect(router.state.location.href).toBe("/setup/calendar?then=%2Fsettings%2Fyou&connected=new");
  press("Add another account");
  expect(await screen.findByLabelText("Client ID")).toHaveValue("");
  press("Back");
  await screen.findByRole("heading", { name: "Connect your calendars and mail" });
  press("Continue");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/settings/you");
  });
});

it("makes the space you chose once, though the sign-in is refused at first", async () => {
  const google = fakeConnections({ refusal: "no_address" });
  const settings = fakeSettings({ spaces: [] }, google);
  renderAt("/settings/connections?open=google");
  fireEvent.click(await screen.findByRole("button", { name: "Work" }));
  await typeCodes();
  press("Sign in at Google");
  expect(await screen.findByRole("alert")).toHaveTextContent("I don't know my own address");

  google.refusal = null;
  await typeCodes();
  press("Sign in at Google");
  await waitFor(() => {
    expect(paths(google).filter((path) => path.endsWith("/sign-in"))).toHaveLength(2);
  });
  expect(settings.writes).toEqual([["POST /api/spaces", { name: "Work" }]]);
  expect(google.connections).toMatchObject([{ space_id: "new-Work" }]);
});

it.each([
  ["follows the kind when it did before", "p", "w"],
  ["stays, and is shown, when it was another", "h", "h"],
])("in the onboarding, the space of an unfinished account %s", async (_, before, after) => {
  const google = fakeConnections({
    connections: [unfinished("a", CLIENT_ID, { space_id: before })],
  });
  fakeOnboarding({ spaces: [...SPACES, space("h", "Household")] }, google);
  renderAt("/setup/calendar?open=a");
  fireEvent.click(await screen.findByRole("button", { name: /^A work or school account/ }));
  const shown = screen.queryByRole("button", { name: "Household" });
  if (after === "h") expect(shown).toHaveAttribute("aria-pressed", "true");
  else expect(shown).toBeNull();
  await typeCodes();
  press("Sign in at Google");

  await waitFor(() => {
    expect(google.writes[0]).toEqual([
      "PATCH /api/connections/a",
      { kind: "work", space_id: after },
    ]);
  });
});

it("stays in Settings to test again, after a sign-in the onboarding never got back", async () => {
  sessionStorage.setItem("jess-sign-in-from", "/setup/calendar");
  const { router } = openSettings("", { connections: [connection("a")] });
  fireEvent.click(await screen.findByRole("button", { name: "Test again" }));

  expect(await screen.findByRole("heading", { name: "It works" })).toBeInTheDocument();
  expect(router.state.location.pathname).toBe("/settings/connections");
});
