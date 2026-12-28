// What to know before a meeting, beside its event (features §14).

import { fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";
import { FakeItems } from "@/test/items";
import { calendar, event } from "@/test/week";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 16, 12) });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const email = (subject: string, link: string): Schemas["NoteLine"]["source"] => ({
  kind: "email",
  subject,
  link,
  at: "2026-12-14T09:00:00Z",
});
const MAIL = "https://mail.google.com/mail/#all/t1";
const NOTES: Schemas["MeetingNotes"] = {
  about: [{ text: "<img src=x onerror=alert(1)> Bring the quote", source: email("Quote", MAIL) }],
  open: [
    { text: "You owe them the plan", source: { kind: "item", item_id: "t1", title: "The plan" } },
    // Text from outside can carry an address that runs
    { text: "They owe you a date", source: email("<b>Date</b>", "javascript:alert(1)") },
  ],
  people: [
    {
      address: "ada@example.org",
      name: "Ada",
      person_id: "p1",
      last_contact: { channel: "meeting", at: "2026-12-10T09:00:00Z", link: null },
    },
    { address: "new@example.org", name: null, person_id: null, last_contact: null },
  ],
  more_people: 2,
  made_at: "2026-12-16T07:00:00Z",
};

it("shows them with where each line comes from, and runs nothing of what others wrote", async () => {
  const at = (hour: number) => new Date(2026, 11, 17, hour).toISOString();
  const kickoff = event("Kickoff", at(9), at(10), { notes: NOTES });
  const held = { events: [kickoff], blocks: [], calendars: [calendar("Work")] };
  serve(new FakeItems([]).routes({ "GET /api/calendar/events": () => Response.json(held) }));
  renderAt("/week");
  fireEvent.click(await screen.findByRole("button", { name: /^Kickoff/ }));

  const before =
    (await screen.findByRole("heading", { name: "Before you go in" })).parentElement ??
    document.body;
  expect(before).toHaveTextContent("<img src=x onerror=alert(1)> Bring the quote");
  expect(before.querySelector("img")).toBeNull();
  expect(within(before).getByRole("link", { name: 'Email "Quote"' })).toHaveAttribute("href", MAIL);

  const open =
    screen.getByRole("heading", { name: "Open between you" }).parentElement ?? document.body;
  expect(within(open).getAllByRole("link")).toHaveLength(1);
  expect(within(open).getByRole("link", { name: "The plan" })).toHaveAttribute(
    "href",
    "/projects/t1",
  );
  expect(open).toHaveTextContent('Email "<b>Date</b>"');

  expect(screen.getByRole("link", { name: "Ada" })).toHaveAttribute("href", "/people/p1");
  expect(screen.getByText("new@example.org").nextElementSibling).toHaveTextContent(
    "You've never met",
  );
  expect(screen.getByText("And 2 more")).toBeInTheDocument();
  expect(screen.getByText(/^Only you see this\./)).toBeInTheDocument();
});
