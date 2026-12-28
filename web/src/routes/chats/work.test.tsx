// The code a reply ran, under its Show work.

import { screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { chat, fakeChats, said, work, you } from "@/test/fake-chats";
import { fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows the code it ran and what that printed, once opened", async () => {
  const tools = [
    { tool: "files_add", status: "done" as const, said: "Put a file", code: null, output: null },
    {
      tool: "code_run",
      status: "done" as const,
      said: "Ran",
      code: "print(3.5 + 4)",
      output: "7.5",
    },
  ];
  const messages = [you("m1", "Add them up"), said("m2", "It is 7.5.", { work: work({ tools }) })];
  fakeChats({ chats: { a: chat("a", { messages }) } });
  renderAt("/chats?open=a");
  const code = await screen.findByText("print(3.5 + 4)");
  expect(code).not.toBeVisible();
  code.closest("details")?.setAttribute("open", "");
  expect(code).toBeVisible();
  expect(screen.getByText("7.5")).toBeVisible();
});
