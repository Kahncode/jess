// "Your mail" in Sort new mail (jess-automations.js): what came of each email, its correction, and the older ones.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeModels, modelAnswers } from "@/test/fake-models";
import { type Answer, fakeEventSource, serve } from "@/test/fakes";

type Sorted = Schemas["SortedEmailView"];

const sorted = (id: string, more: Partial<Sorted> = {}): Sorted => ({
  email_id: id,
  connection_id: "c1",
  sender: `${id}@example.com`,
  sender_name: `From ${id}`,
  subject: `About ${id}`,
  at: "2026-12-17T08:00:00Z",
  sorted_at: "2026-12-17T08:10:00Z",
  outcome: "sorted",
  needs_you: false,
  corrected: null,
  calls_for: [],
  capture_id: null,
  reply: null,
  ...more,
});

const SORTING: Schemas["AutomationView"] = {
  name: "Sort new mail",
  kind: "routine",
  group: "later",
  routine: "mail.sort",
  condition_id: null,
  reminder_id: null,
  follow_id: null,
  item_id: null,
  space_id: null,
  next_at: null,
  last_result: null,
  paused: null,
  cost: 0,
  scripts: [],
  skills: [],
  runs: [],
};

function jess(answers: Record<string, Answer>) {
  serve({
    ...modelAnswers(fakeModels()),
    "GET /api/session": () => Response.json({ id: "s" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, region_override: "GB" }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/automations": () => Response.json([SORTING]),
    ...answers,
  });
  renderAt("/automations?open=routine:mail.sort");
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T10:00:00Z") });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const list = () => screen.findByRole("region", { name: "Your mail" });

it("says what came of each email, and corrects one in place", async () => {
  const emails = [
    sorted("floor", { needs_you: true, calls_for: ["reply"], reply: "sent" }),
    sorted("trip", { needs_you: true, calls_for: ["task"], capture_id: "k1" }),
    sorted("orders", { outcome: "held_back", needs_you: null }),
    sorted("news"),
  ];
  const put: unknown[] = [];
  jess({
    "GET /api/mail/sorted": () => Response.json(emails),
    "PUT /api/mail/sorted/news/correction": (_, { body }) => {
      put.push(body);
      emails[3] = sorted("news", { needs_you: true, corrected: true });
      return Response.json({ change_set_id: "x", summary: "Noted", value: null });
    },
  });
  const mail = await list();
  expect(await within(mail).findByText(/Answered/)).toBeInTheDocument();
  expect(within(mail).getByRole("link", { name: /^See what I found: From trip/ })).toHaveAttribute(
    "href",
    "/added/k1",
  );
  expect(within(mail).getByRole("button", { name: /^Read it anyway: From orders/ })).toBeVisible();
  fireEvent.click(within(mail).getByRole("button", { name: "It matters: From news, About news" }));
  expect(within(mail).getByText(/You said it matters/)).toBeInTheDocument();
  await waitFor(() => {
    expect(put).toEqual([{ matters: true }]);
  });
  expect(
    await within(mail).findByRole("button", { name: /^It doesn't matter: From news/ }),
  ).toBeInTheDocument();
});

it("reads older ones as they come into view, each once", async () => {
  let look: (seen: { isIntersecting: boolean }[]) => void = () => undefined;
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(seen: typeof look) {
        look = seen;
      }
      observe() {
        /* The test says when */
      }
      disconnect() {
        /* Nothing is kept */
      }
    },
  );
  const page = Array.from({ length: 50 }, (_, i) => sorted(`m${String(i)}`));
  const asked: (string | null)[] = [];
  jess({
    "GET /api/mail/sorted": (url) => {
      asked.push(url.searchParams.get("before"));
      return Response.json(url.searchParams.has("before") ? [sorted("last")] : page);
    },
  });
  const mail = await list();
  await within(mail).findByRole("button", { name: "Show older ones" });
  look([{ isIntersecting: true }]);
  expect(await within(mail).findByText("From last")).toBeInTheDocument();
  expect(asked).toEqual([null, "m49"]);
  expect(within(mail).queryByRole("button", { name: "Show older ones" })).toBeNull();
});

it("says when older ones can't be read, and tries again only by a press", async () => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(private readonly seen: (entries: { isIntersecting: boolean }[]) => void) {}
      observe() {
        // The end is in view, always
        this.seen([{ isIntersecting: true }]);
      }
      disconnect() {
        /* Nothing is kept */
      }
    },
  );
  const page = Array.from({ length: 50 }, (_, i) => sorted(`m${String(i)}`));
  let broken = true;
  let older = 0;
  jess({
    "GET /api/mail/sorted": (url) => {
      if (!url.searchParams.has("before")) return Response.json(page);
      older += 1;
      return broken
        ? Response.json({ error: "internal" }, { status: 500 })
        : Response.json([sorted("last")]);
    },
  });
  const mail = await list();
  expect(await within(mail).findByRole("alert")).toHaveTextContent("couldn't read the older ones");
  expect(older).toBe(1);
  broken = false;
  fireEvent.click(within(mail).getByRole("button", { name: "Show older ones" }));
  expect(await within(mail).findByText("From last")).toBeInTheDocument();
  expect(within(mail).queryByRole("alert")).toBeNull();
  expect(older).toBe(2);
});
