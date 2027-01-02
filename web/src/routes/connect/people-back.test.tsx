// How far back to look for the people you know (features §14, D146), once an account's mail is connected.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import {
  connection,
  type FakeConnections,
  fakeConnections,
  lookingBack,
  PERMISSIONS,
} from "@/test/fake-connections";
import { fakeSettings, space } from "@/test/fake-settings";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

const choice: Schemas["MailChoice"] = { on: true, send: false, organize: false, auto_reply: false };
const WITH_MAIL = connection("a", {
  granted: [...PERMISSIONS, "mail_read", "mail_labels", "mail_drafts"],
  mail: { choice, can_send: "no" },
});

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function open(address: string, held: Partial<FakeConnections>) {
  const google = fakeConnections(held);
  fakeSettings({ spaces: [space("p", "Personal")], settings: { locale: "en-GB" } }, google);
  renderAt(`/settings/connections${address}`);
  return google;
}

const choices = async () => within(await screen.findByRole("group", { name: "How far back" }));

it("looks at nothing before you say, after connecting, then says how far it got", async () => {
  const google = open("?connected=a", { connections: [WITH_MAIL] });
  const offered = await choices();
  expect(offered.queryByRole("button", { pressed: true })).toBeNull();
  const asked = () => google.writes.filter(([path]) => path.endsWith("/people"));
  expect(asked()).toEqual([]);

  fireEvent.click(offered.getByRole("button", { name: /^A year/ }));
  expect(await screen.findByText(/: 34 people in 210 emails$/)).toBeInTheDocument();
  expect(offered.getByRole("button", { name: /^A year/ })).toHaveAttribute("aria-pressed", "true");
  expect(asked()).toEqual([["PUT /api/connections/a/people", { back: "year" }]]);

  google.lookingBack = [lookingBack("a", { state: "done", emails: 300, people: 41 })];
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["people_lookbacks"] });
  });
  expect(await screen.findByText("Done: 41 people in 300 emails")).toBeInTheDocument();
});

it("is changed later in Connections", async () => {
  const google = open("?open=a", {
    connections: [WITH_MAIL],
    lookingBack: [lookingBack("a", { state: "done" })],
  });
  const offered = await choices();
  fireEvent.click(offered.getByRole("button", { name: /^Don't look back/ }));
  await waitFor(() => {
    expect(google.writes).toEqual([["PUT /api/connections/a/people", { back: "none" }]]);
  });
});

it("asks nothing about an account whose mail is left out", async () => {
  open("?open=a", { connections: [connection("a")] });
  await screen.findByRole("heading", { name: "Mail" });
  expect(screen.queryByRole("group", { name: "How far back" })).toBeNull();
});
