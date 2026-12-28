// The interview about how you write, in its chat (daily-4-chats.js, Voice interview; D145).

import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { chat, fakeChats, said, you } from "@/test/fake-chats";
import { fakeEventSource } from "@/test/fakes";
import { fakeWriting, interview } from "@/test/fake-writing";
import { DENTIST } from "@/test/inbox";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const TALK = [you("1", "How you write"), said("2", "To clients you answer in the first line.")];
const SO_FAR = {
  asked: 4,
  parts: [
    {
      name: "Clients",
      seen: "The answer first.",
      said: [{ question: "On purpose?", answer: "Yes" }],
    },
    { name: "Friends", seen: "", said: [] },
  ],
};

it("opens again where it was left, with what it gathered beside it", async () => {
  const { answers } = fakeWriting({ interview: interview(), soFar: SO_FAR });
  const one = chat("c1", { title: "How you write", messages: TALK, question: DENTIST });
  fakeChats({ chats: { c1: one } }, answers);
  renderAt("/chats?open=c1");

  const beside = within(await screen.findByRole("complementary", { name: "How you write" }));
  expect(await beside.findByText("The answer first.")).toBeInTheDocument();
  expect(beside.getByText("On purpose?").closest("dd")).toHaveTextContent("Yes");
  expect(beside.getByText("Friends").nextElementSibling).toHaveTextContent("Not asked yet");
  expect(screen.getByText(/^Question 4 of about 10\./)).toBeInTheDocument();
  // Its opening words are Jess's own, not something you said
  const talk = document.querySelector<HTMLElement>(".talk-lines");
  expect(talk).not.toHaveTextContent("How you write");
});

it("isn't what another chat is", async () => {
  const { answers } = fakeWriting({ interview: interview({ chat_id: "other" }), soFar: SO_FAR });
  fakeChats({ chats: { c1: chat("c1", { messages: TALK }) } }, answers);
  renderAt("/chats?open=c1");
  await screen.findByText("To clients you answer in the first line.");
  expect(screen.queryByRole("complementary", { name: "How you write" })).toBeNull();
});
