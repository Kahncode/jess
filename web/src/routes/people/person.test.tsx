// A person's page (features §16c, D146): with no page in the Brain, their history as one scrolls, and keep in touch.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { type Answer, fakeEventSource, serve } from "@/test/fakes";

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

function open(
  contacts: Schemas["ContactView"][],
  more: Partial<Person> = {},
  answers: Record<string, Answer> = {},
) {
  const person: Person = {
    id: "p1",
    name: "Ada",
    page: null,
    company: null,
    addresses: [
      {
        id: "a1",
        channel: "email",
        address: "ada@example.org",
        claimed_by: null,
        by_mail: false,
      },
    ],
    hours: null,
    hours_said_on: null,
    claimed_hours: null,
    last_contact: null,
    keep_in_touch: null,
    ...more,
  };
  const asked: (string | null)[] = [];
  const rhythms: unknown[] = [];
  serve({
    "GET /api/session": () => Response.json({ id: "s1" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, locale: "en-GB" }),
    "GET /api/people/p1": () => Response.json(person),
    "GET /api/people/p1/history": (url) => {
      const before = url.searchParams.get("before");
      asked.push(before);
      const older = contacts.filter(({ at }) => !before || at < before);
      const history = { last_contact: null, usually_answers_in_min: null };
      return Response.json({ ...history, contacts: older.slice(0, 50) });
    },
    "PUT /api/people/p1/keep-in-touch": (_, { body }) => {
      const { every_days } = body as { every_days: number | null };
      rhythms.push(every_days);
      person.keep_in_touch =
        every_days === null ? null : { every_days, next_on: "2027-01-28", item_id: "f1" };
      return Response.json({ change_set_id: "c1", summary: "Changed it", value: person });
    },
    ...answers,
  });
  renderAt("/people/p1");
  return { asked, rhythms, person };
}

const lines = () => screen.getAllByText(/^(Ada wrote to you|You wrote to Ada|You met)/);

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
  fireEvent.click(await screen.findByRole("button", { name: "Every 6 weeks" }));
  expect(await screen.findByText(/^Every 6 weeks\. Next on /)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open the follow-up" })).toHaveAttribute(
    "href",
    "/projects/f1",
  );

  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  const form = within(screen.getByRole("form", { name: "Another rhythm" }));
  fireEvent.change(form.getByRole("spinbutton"), { target: { value: "2" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(/^Every 2 weeks\./)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Stop" }));
  expect(await screen.findByText(/^Off\./)).toBeInTheDocument();
  expect(rhythms).toEqual([42, 14, null]);
});

it("leaves an address someone else claimed to you", async () => {
  const claimed = {
    id: "a2",
    channel: "phone",
    address: "555",
    claimed_by: "an email",
    by_mail: false,
  } as const;
  const confirmed = vi.fn(() => {
    person.addresses = [{ ...claimed, claimed_by: null }];
    return Response.json({ change_set_id: "c1", summary: "Changed it", value: null });
  });
  const { person } = open(
    [],
    { addresses: [claimed] },
    {
      "POST /api/addresses/a2/confirm": confirmed,
    },
  );
  expect(await screen.findByText("An email says so")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Confirm: 555" }));
  await waitFor(() => {
    expect(screen.queryByText("An email says so")).toBeNull();
  });
  expect(confirmed).toHaveBeenCalledOnce();
});
