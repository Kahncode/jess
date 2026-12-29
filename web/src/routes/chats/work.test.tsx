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

it("links the pages a reply is from, by title for two of one site, and only those of the web", async () => {
  const page = (address: string, title: string) => ({
    address,
    title,
    read_at: new Date().toJSON(),
  });
  const pages = [
    page("https://www.trains.example/ski", "Trains to the snow"),
    page("https://rail.example/out", "Going *out*"),
    page("http://rail.example/back", "Coming back"),
    page("javascript:alert(1)", "Not a page"),
  ];
  const tools = [
    { tool: "web_open", status: "failed" as const, said: "page_unread", code: null, output: null },
  ];
  const messages = [said("m1", "Take the 08:10.", { pages, work: work({ tools }) })];
  fakeChats({ chats: { a: chat("a", { messages }) } });
  renderAt("/chats?open=a");
  const line = (await screen.findByText(/^From/)).closest("p");
  expect(line).toHaveTextContent(
    /^From trains\.example, Going \*out\*, Coming back and Not a page, today \d/,
  );
  const links = [...(line?.querySelectorAll("a") ?? [])];
  expect(links.map((link) => [link.textContent, link.href, link.title])).toEqual([
    ["trains.example", "https://www.trains.example/ski", "Trains to the snow"],
    ["Going *out*", "https://rail.example/out", "rail.example"],
    ["Coming back", "http://rail.example/back", "rail.example"],
  ]);
  for (const link of links) expect(link).toHaveAttribute("rel", "noopener noreferrer");
  expect(screen.getByText(/^Couldn't read a page/)).toBeInTheDocument();
});
