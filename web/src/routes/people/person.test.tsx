// A person opened from where they are named (features §16c, D146): their page in the Brain; with none, their name with
// the same parts. And those parts' history, read back as one scrolls, and keep in touch.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeBrain, page } from "@/test/fake-brain";
import { hoursOf, person as personOf } from "@/test/fake-people";
import { fakeEventSource } from "@/test/fakes";

type Person = Schemas["PersonView"];

const NOW = Date.parse("2026-12-17T12:00:00Z");
const HOUR = 3_600_000;

let seeEnd: () => void = () => undefined;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(seen: (entries: { isIntersecting: boolean }[]) => void) {
        seeEnd = () => {
          seen([{ isIntersecting: true }]);
        };
      }
      observe = () => undefined;
      disconnect = () => undefined;
    },
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const contact = (
  n: number,
  more: Partial<Schemas["ContactView"]> = {},
): Schemas["ContactView"] => ({
  id: `c${String(n)}`,
  address: "ada@example.org",
  at: new Date(NOW - n * HOUR).toISOString(),
  calendar_id: null,
  channel: "email",
  connection_id: "a",
  direction: "received",
  email_id: `e${String(n)}`,
  event_id: null,
  link: null,
  thread_id: `t${String(n)}`,
  title: `Subject ${String(n)}`,
  ...more,
});

/** Ada, opened by her address. Each write changes her as Jess would. */
function open(contacts: Schemas["ContactView"][], more: Partial<Person> = {}) {
  const email = { channel: "email", claimed_by: null, by_mail: false } as const;
  const addresses = [{ ...email, id: "a1", address: "ada@example.org" }];
  const ada = personOf("p1", { name: "Ada", addresses, ...more });
  const asked: (string | null)[] = [];
  const rhythms: unknown[] = [];
  const changed = () =>
    Response.json({ change_set_id: "c1", summary: "Changed it", value: { ...ada } });
  fakeBrain([page("people/Ada.md", { kind: "person", text: "She runs the print shop." })], {
    "GET /api/settings": () => Response.json({ shortcuts: {}, region_override: "GB" }),
    "GET /api/people": () => Response.json([personOf("p2", { name: "Ada" }), ada]),
    "GET /api/people/p1/history": (url) => {
      const before = url.searchParams.get("before");
      asked.push(before);
      const older = contacts.filter(({ at }) => !before || at < before);
      const history = { last_contact: null, usually_answers_in_min: null };
      return Response.json({ ...history, contacts: older.slice(0, 50) });
    },
    "PUT /api/people/p1/hours": (_, { body }) => {
      ada.hours = body as Schemas["PersonHours"];
      return changed();
    },
    "PUT /api/people/p1/keep-in-touch": (_, { body }) => {
      const { every_days } = body as { every_days: number | null };
      rhythms.push(every_days);
      ada.keep_in_touch =
        every_days === null ? null : { every_days, next_on: "2027-01-28", item_id: "f1" };
      return changed();
    },
  });
  return { asked, rhythms, router: renderAt("/people/p1").router };
}

const lines = () => screen.getAllByText(/^(Ada wrote to you|You wrote to Ada|You met)/);

it("opens their page in the Brain when they have one", async () => {
  const { router } = open([contact(1)], { page: "people/Ada.md" });
  expect(await screen.findByText("She runs the print shop.")).toBeInTheDocument();
  expect(router.state.location.href).toBe("/brain?open=people%2FAda.md");
  await screen.findByText(/^Email "Subject 1", today/);
  const parts = screen.getAllByRole("region").map((each) => each.getAttribute("aria-label"));
  expect(parts).toEqual(["When Ada can be reached", "Last contact", "Addresses"]);
});

it("changes the hours of someone with no page in the Brain", async () => {
  open([], { hours: hoursOf("Europe/Lisbon", "09:00", "12:00") });
  const hours = within(await screen.findByRole("region", { name: "When Ada can be reached" }));
  fireEvent.click(hours.getByRole("button", { name: /^Change when/ }));
  fireEvent.change(hours.getByLabelText("To"), { target: { value: "13:00" } });
  fireEvent.click(hours.getByRole("button", { name: "Save" }));
  expect(await hours.findByText("Mon to Fri, 09:00 to 13:00")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Undo/ })).toBeInTheDocument();
});

it("opens someone with no page in the Brain, and reads their history back as you scroll", async () => {
  const twice = contact(1, { id: "again", address: "ada@work.example" });
  const { asked } = open([
    contact(1),
    twice,
    contact(2, {
      channel: "meeting",
      direction: "met",
      email_id: null,
      event_id: "v",
      title: "Review",
    }),
    ...Array.from({ length: 60 }, (_, i) => contact(i + 3)),
  ]);

  expect(await screen.findByRole("heading", { level: 1, name: "Ada" })).toBeInTheDocument();
  expect(await screen.findByText(/^Email "Subject 1", today/)).toBeInTheDocument();
  expect(screen.getByText(/^Review, today/)).toBeInTheDocument();
  expect(screen.getByText("ada@example.org")).toBeInTheDocument();
  // An email to two of their addresses is one
  expect(lines()).toHaveLength(3);

  fireEvent.click(screen.getByRole("button", { name: "Show more" }));
  expect(lines()).toHaveLength(49);
  act(() => {
    seeEnd();
  });
  await waitFor(() => {
    expect(lines()).toHaveLength(62);
  });
  expect(asked).toHaveLength(2);
  expect(screen.queryByRole("button", { name: "Show older ones" })).toBeNull();
});

it("reminds you at the rhythm you choose, until you stop it", async () => {
  const { rhythms } = open([]);
  fireEvent.click(await screen.findByRole("button", { name: "Keep in touch every 6 weeks" }));
  expect(await screen.findByText(/^Every 6 weeks\. Next on /)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open the follow-up" })).toHaveAttribute(
    "href",
    "/projects/f1",
  );

  // The button pressed is gone: the focus is on the one beside it
  const change = screen.getByRole("button", { name: "Change how often to keep in touch" });
  await waitFor(() => {
    expect(change).toHaveFocus();
  });
  fireEvent.click(change);
  const form = within(screen.getByRole("form", { name: "Another rhythm" }));
  fireEvent.change(form.getByRole("spinbutton"), { target: { value: "2" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/^Every 2 weeks\./)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Stop keeping in touch" }));
  expect(await screen.findByText(/^Off\./)).toBeInTheDocument();
  expect(rhythms).toEqual([42, 14, null]);
});
