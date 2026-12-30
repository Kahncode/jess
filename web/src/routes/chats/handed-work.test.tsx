// Work a chat handed to the background (daily-4-chats.js, "Working" and "Reported back").

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, listed, said, work, you } from "@/test/fake-chats";
import { fakeEventSource } from "@/test/fakes";
import { DENTIST } from "@/test/inbox";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const handed = (
  id: string,
  title: string,
  more: Partial<Schemas["WorkView"]> = {},
): Schemas["WorkView"] => ({
  id,
  title,
  state: "working",
  doing: null,
  since: "2026-12-17T09:40:00Z",
  question: null,
  ...more,
});

const SO_FAR = "| Shop | A week |\n|---|---|\n| First | €260 |";

function open(more: Partial<Schemas["ChatView"]>, listedAs: Partial<Schemas["ChatListed"]> = {}) {
  const messages = [you("m1", "Find skis"), said("m2", "I'll report back here.")];
  const jess = fakeChats({
    chats: { a: chat("a", { messages, ...more }) },
    list: [listed("a", "Skis", listedAs)],
  });
  renderAt("/chats?open=a");
  return jess;
}

const fieldOf = async () => {
  const field = await screen.findByRole("textbox", { name: "Reply" });
  const button = () =>
    within(field.closest("form") ?? field).getByRole("button", { name: /^(Send|Stop)$/ });
  return { field, button };
};

it("shows where the work is, with what it has so far beside it, and stops it from the empty field", async () => {
  const jess = open(
    {
      work: [handed("w1", "Skis", { doing: "Reading the **third** shop" })],
      made: { name: "The comparison", text: SO_FAR, so_far: true },
    },
    { state: "working", gist: "Reading the third shop" },
  );
  expect(
    await screen.findByText("Reading the third shop", { selector: "[role=status] *" }),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: /^Skis/ })).toHaveTextContent("Working");
  const panel = screen.getByRole("complementary", { name: "The comparison" });
  expect(within(panel).getByRole("heading", { name: "So far" })).toBeInTheDocument();
  expect(within(panel).getByRole("cell", { name: "€260" })).toBeInTheDocument();

  const { field, button } = await fieldOf();
  fireEvent.change(field, { target: { value: "And boots" } });
  expect(button()).toHaveAccessibleName("Send");
  fireEvent.change(field, { target: { value: "" } });
  fireEvent.click(button());
  await waitFor(() => {
    expect(jess.writes.map(([path]) => path)).toEqual(["POST /api/chats/a/work/w1/stop"]);
  });
});

it("names each of several, and stops one alone", async () => {
  const jess = open({ work: [handed("w1", "Skis"), handed("w2", "Trains", { doing: "Reading" })] });
  expect(await screen.findByText("Skis: Working on it")).toBeInTheDocument();
  expect(screen.getByText("Trains: Reading")).toBeInTheDocument();
  expect((await fieldOf()).button()).toHaveAccessibleName("Send");
  fireEvent.click(screen.getByRole("button", { name: "Stop Trains" }));
  await waitFor(() => {
    expect(jess.writes.map(([path]) => path)).toEqual(["POST /api/chats/a/work/w2/stop"]);
  });
});

it("asks its question in the chat", async () => {
  const waits = {
    state: "waiting" as const,
    doing: "Two shops have both sizes.",
    question: DENTIST,
  };
  open({ work: [handed("w1", "Skis", waits)] });
  expect(await screen.findByText(DENTIST.payload.title)).toBeInTheDocument();
  expect(screen.getByText("Two shops have both sizes.")).toBeInTheDocument();
  expect(screen.getByText(/^Also in your Inbox/)).toBeInTheDocument();
});

it("reports as a message that says how long it worked, with what it made beside it", async () => {
  const report = said("m3", "Take the 08:10.", { work: work({ background: true, seconds: 240 }) });
  open(
    {
      messages: [you("m1", "Which trains?"), report],
      made: { name: "The trains", text: "### Going out\n\n" + SO_FAR, so_far: false },
    },
    { state: "reported_back", gist: "Take the 08:10." },
  );
  expect(await screen.findByText("Worked in the background for 4 minutes")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Skis/ })).toHaveTextContent("Reported back");
  const panel = screen.getByRole("complementary", { name: "The trains" });
  expect(within(panel).getByRole("heading", { name: "Going out" })).toBeInTheDocument();
  expect(within(panel).queryByText("So far")).toBeNull();
  expect((await fieldOf()).button()).toHaveAccessibleName("Send");
});
