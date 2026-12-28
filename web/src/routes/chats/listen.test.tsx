// Listen on each reply (features §22): heard on every screen, one at a time.

import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { stopReading } from "@/lib/reading";
import { renderAt } from "@/test/app";
import { chat, fakeChats, said, you } from "@/test/fake-chats";
import { PICKED, READS } from "@/test/fake-models";
import { fakeSound, sound } from "@/test/fake-sound";
import { type Answer, fakeEventSource } from "@/test/fakes";

const asked: unknown[] = [];

beforeEach(() => {
  asked.length = 0;
  fakeEventSource();
  fakeSound();
});

afterEach(() => {
  act(stopReading);
  vi.unstubAllGlobals();
});

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

function open(choices = READS, reading: Answer = () => sound(20)) {
  const messages = [you("m1", "When?"), said("m2", "**Thursday**."), said("m3", "Or Friday.")];
  fakeChats(
    { chats: { a: chat("a", { messages }) } },
    {
      "GET /api/models/roles": () => Response.json(choices),
      "POST /api/reading": (url, sent) => {
        asked.push(sent.body);
        return reading(url, sent);
      },
    },
  );
  return renderAt("/chats?open=a");
}

it("reads one reply at a time, and goes on with its controls when the screen changes", async () => {
  const { router } = open();
  const [first, second] = await screen.findAllByRole("button", { name: "Listen to this reply" });
  if (!first || !second) throw new Error("Each reply has a Listen, yours has none");
  first.focus();
  fireEvent.click(first);
  await screen.findByRole("button", { name: "Pause reading this reply" });
  expect(first).toHaveFocus();
  fireEvent.click(second);
  await waitFor(() => {
    expect(asked).toEqual([{ text: "Thursday." }, { text: "Or Friday." }]);
  });
  expect(first).toHaveAccessibleName("Listen to this reply");
  expect(second).toHaveAccessibleName("Pause reading this reply");
  expect(screen.queryByRole("region", { name: "Reading aloud" })).toBeNull();

  await act(() => router.navigate({ href: "/activity" }));
  await screen.findByRole("region", { name: "Reading aloud" });
  press("Pause reading aloud");
  press("Resume reading aloud");
  press("Stop reading aloud");
  expect(screen.queryByRole("region", { name: "Reading aloud" })).toBeNull();
});

it("says why it can't at a spending limit", async () => {
  const { router } = open(READS, () => Response.json({ error: "over_limit" }, { status: 409 }));
  const [first] = await screen.findAllByRole("button", { name: "Listen to this reply" });
  if (first) fireEvent.click(first);
  expect(await screen.findByRole("alert")).toHaveTextContent("would go over a spending limit");
  expect(first).toHaveAccessibleName("Listen to this reply");
  await act(() => router.navigate({ href: "/activity" }));
  expect(screen.queryByText(/would go over a spending limit/)).toBeNull();
});

it("has no Listen without a model that reads aloud", async () => {
  open(PICKED);
  await screen.findByText("Or Friday.");
  expect(screen.queryByRole("button", { name: /Listen/ })).toBeNull();
});
