// Settings, How you write (features §14, D145): its parts, what is typed and not saved yet, and starting the interview.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { chat } from "@/test/fake-chats";
import { connection, fakeConnections } from "@/test/fake-connections";
import { fakeSettings } from "@/test/fake-settings";
import { everywhere, type FakeWriting, fakeWriting, interview, part } from "@/test/fake-writing";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const SHORT = everywhere("Short.");
const CLIENTS = part("Clients", "The answer first.", {
  connection_id: "work",
  audience: "outside my company",
});
const PARTS = [SHORT, CLIENTS];

function open(held: Partial<FakeWriting>, starts = () => interview()) {
  const { state, answers } = fakeWriting(held, starts);
  const work = connection("work", { kind: "work" });
  fakeSettings({}, fakeConnections({ connections: [work] }), {
    ...answers,
    "GET /api/decisions": () => Response.json({ today: [], this_week: [], no_rush: [] }),
    "GET /api/chats": () => Response.json({ chats: [], next_offset: null }),
    "GET /api/chats/*": () => Response.json(chat("c1", { title: "How you write" })),
  });
  return { state, ...renderAt("/settings/how-you-write") };
}

const field = (name: string) => screen.findByRole("textbox", { name });
const type = async (name: string, value: string) => {
  fireEvent.change(await field(name), { target: { value } });
};
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const changed = (tables: string[]) => {
  act(() => {
    FakeEventSource.latest().emit("changed", { tables });
  });
};

it("saves each part you typed in, and only those within the most a part holds", async () => {
  const { state } = open({ parts: PARTS });
  expect(await screen.findByText("Work account, outside my company")).toBeInTheDocument();
  await type("Clients", "x".repeat(41));
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

  await type("Clients", "One question.");
  await type("Everywhere", "Plain.");
  press("Save");

  await waitFor(() => {
    expect(state.parts.map(({ text }) => text)).toEqual(["Plain.", "One question."]);
  });
  // The part whole: what is left out of it would no longer limit it
  expect(state.writes.at(0)?.[1]).toMatchObject({
    part: { connection_id: "work", audience: "outside my company" },
  });
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
});

it("asks before leaving loses what you typed, and stays with it", async () => {
  const { router } = open({ parts: PARTS });
  await type("Everywhere", "Not saved");
  const leave = async () => {
    void router.navigate({ to: "/settings/$page", params: { page: "devices" } });
    return within(await screen.findByRole("dialog", { name: "Leave without saving?" }));
  };

  fireEvent.click((await leave()).getByRole("button", { name: "Stay here" }));
  // It closes a moment after the press: until then, leaving again would find this one, not the next
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(router.state.location.pathname).toBe("/settings/how-you-write");
  expect(await field("Everywhere")).toHaveValue("Not saved");

  fireEvent.click((await leave()).getByRole("button", { name: "Leave it unsaved" }));
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/settings/devices");
  });
});

it("lets you keep yours when the part was saved elsewhere since", async () => {
  const { state } = open({ parts: PARTS });
  await type("Clients", "Mine.");
  state.parts = [SHORT, { ...CLIENTS, text: "Theirs.", version: "7" }];
  press("Save");

  const since = await screen.findByRole("region", { name: "Saved since" });
  expect(since).toHaveTextContent("Theirs.");
  expect(await field("Clients")).toHaveValue("Mine.");
  press("Keep mine");
  await waitFor(() => {
    expect(state.parts[1]).toMatchObject({ text: "Mine.", version: "8" });
  });
});

it("keeps what you typed in a part that was removed elsewhere, to add again", async () => {
  const { state } = open({ parts: PARTS });
  await type("Clients", "Mine.");
  state.parts = PARTS.slice(0, 1);
  changed(["writing_pages"]);

  expect(await screen.findByText("Clients was removed while you were writing")).toBeInTheDocument();
  press("Add it again");
  await waitFor(() => {
    expect(state.parts[1]).toMatchObject({ name: "Clients", text: "Mine.", connection_id: "work" });
  });
});

it("adds a part and removes one, asking first only for what isn't saved; Everywhere stays", async () => {
  const { state } = open({ parts: PARTS });
  await field("Everywhere");
  expect(screen.queryByRole("button", { name: "Remove Everywhere" })).toBeNull();

  press("Add a place or an audience");
  await type("Its name", "Friends");
  fireEvent.change(screen.getByRole("combobox", { name: "Where" }), {
    target: { value: "whatsapp" },
  });
  press("Add it");
  await type("Friends", "One line.");
  expect(state.parts[2]).toMatchObject({ name: "Friends", channel: "whatsapp" });

  press("Remove Friends");
  expect(state.parts).toHaveLength(3);
  fireEvent.click(await screen.findByRole("button", { name: "Remove it" }));
  await waitFor(() => {
    expect(state.parts).toHaveLength(2);
  });
  press("Remove Clients");
  await waitFor(() => {
    expect(state.parts).toHaveLength(1);
  });
});

it("starts the interview from the empty page, and opens its chat once the emails are read", async () => {
  let read = false;
  const { state, router } = open({ parts: [everywhere("")] }, () =>
    interview(read ? {} : { state: "reading", chat_id: null, emails: 0 }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Start" }));
  expect(await screen.findByText("Reading emails you sent")).toBeInTheDocument();

  read = true;
  state.interview = interview({ state: "ready", chat_id: null });
  changed(["writing_interviews"]);
  await waitFor(() => {
    expect(router.state.location.href).toBe("/chats?open=c1");
  });
});

it("says the page was read from an interview only once it is done", async () => {
  const { state } = open({ parts: PARTS, interview: interview() });
  expect(await screen.findByText(/^Read from what you change/)).toBeInTheDocument();
  state.interview = interview({ state: "done" });
  changed(["writing_interviews"]);
  expect(await screen.findByText(/^Read from 30 emails you sent, your interview/)).toBeVisible();
});

it("goes on with the interview you left halfway", async () => {
  const { router } = open({ parts: [everywhere("")], interview: interview() });
  fireEvent.click(await screen.findByRole("button", { name: "Go on with the interview" }));
  await waitFor(() => {
    expect(router.state.location.href).toBe("/chats?open=c1");
  });
});
