import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { chat, fakeChats, said, work, you } from "@/test/fake-chats";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

beforeEach(fakeEventSource);

afterEach(() => {
  vi.unstubAllGlobals();
});

const stream = () => {
  const reply = FakeEventSource.opened.findLast(({ url }) => url.startsWith("/api/runs/"));
  if (!reply) throw new Error("No reply is followed");
  return reply;
};

it("opens the list a tool made, once it ends, and leaves a link to it", async () => {
  const opens = "/projects?space=home&status=waiting&called=Waiting+at+Home";
  const asked = you("m1", "Show me what waits for someone in Home");
  const jess = fakeChats({ chats: { a: chat("a", { messages: [asked], replying: "run" }) } });
  const { router } = renderAt("/chats?open=a");
  await screen.findByText("Working on it");
  const whole = said("m2", "Here it is.", { work: work({ opens }) });
  jess.chats.a = chat("a", { messages: [asked, whole] });
  act(() => {
    stream().emit("end");
  });
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/projects");
  });
  expect(router.state.location.search).toMatchObject({ space: "home", status: "waiting" });
  act(() => {
    router.history.back();
  });
  const link = await screen.findByRole("link", { name: "Open “Waiting at Home”" });
  expect(link).toHaveAttribute("href", opens);
});
