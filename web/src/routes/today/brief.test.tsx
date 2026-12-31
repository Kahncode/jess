import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { dayView } from "@/test/day";
import { fakeJess } from "@/test/fake-jess";
import { PICKED, READS } from "@/test/fake-models";
import { lastRuns, part, routineRun, row } from "@/test/fake-runs";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();
beforeEach(() => {
  localStorage.clear();
  vi.setSystemTime(new Date(2026, 11, 17, 9));
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
});

const MORNING = new Date(2026, 11, 17, 7);
const MATTERS = part("brief.matters", "What matters most", {
  rows: [
    row("Write the quote", {
      note: "Next: Check the numbers",
      at: new Date(2026, 11, 17, 11).toISOString(),
      due: "2026-12-18",
      link: { to: "item", id: "quote" },
    }),
  ],
});

/** Jess with this brief, and what slipped the day before. */
function jess(brief: ReturnType<typeof routineRun>, choices = PICKED) {
  const done: string[] = [];
  const fake = fakeJess([], {
    "GET /api/days/*": (url) => {
      if (fake.state.offline) throw new TypeError("Failed to fetch");
      return Response.json(dayView({ day: url.pathname.split("/")[3] ?? "" }));
    },
    "GET /api/models/roles": () => Response.json(choices),
    ...lastRuns({ brief }),
    "GET /api/routines": () => {
      if (fake.state.offline) throw new TypeError("Failed to fetch");
      return lastRuns({ brief })["GET /api/routines"]?.(new URL(location.origin), {
        method: "GET",
        headers: new Headers(),
        body: null,
      }) as Response;
    },
    "GET /api/plan/slipped/2026-12-16": () =>
      Response.json({
        day: "2026-12-16",
        refusal: null,
        tasks: ["prices"].map((id) => ({
          item_id: id,
          title: "Review the pricing page",
          was: { starts_at: MORNING.toISOString(), ends_at: MORNING.toISOString() },
          now: null,
          change_set_id: null,
          done: done.includes(id),
          taken_by: [],
          put_off: 1,
          decision_id: null,
        })),
      }),
    "POST /api/items/*/complete": (url) => {
      done.push(url.pathname.split("/")[3] ?? "");
      return Response.json({ change_set_id: "c1", summary: "Done", value: {} });
    },
  });
  return { ...fake, done };
}

const brief = () => screen.findByRole("region", { name: "Your morning brief" });

it("shows the brief over the day until you close it, then behind its link", async () => {
  jess(
    routineRun(
      "brief",
      MORNING,
      [
        part("brief.day", "Your day", { rows: [row("Stand-up")] }),
        MATTERS,
        part("brief.answers", "Messages to answer", { state: "nothing" }),
      ],
      { lines: ["The quote is what counts, by {{date:2026-12-18}}."] },
    ),
  );
  const first = renderAt("/today");
  const card = within(await brief());
  expect(card.getByText("The quote is what counts, by Tomorrow.")).toBeInTheDocument();
  // What the page under it shows, and what has nothing to say, aren't there
  expect(card.getAllByRole("region").map((each) => each.getAttribute("aria-label"))).toEqual([
    "What matters most",
  ]);
  const quote = card.getByRole("link", { name: /Write the quote/ });
  expect(quote).toHaveAttribute("href", "/projects/quote");
  expect(quote).toHaveTextContent("Next: Check the numbers, 11:00");
  expect(quote).toHaveTextContent("Due tomorrow");
  expect(card.queryByRole("button", { name: /Listen/ })).toBeNull();

  tap("Close");
  const link = await screen.findByRole("button", { name: "Read this morning's brief" });
  expect(link).toHaveFocus();
  first.unmount();
  renderAt("/today");
  tap((await screen.findByRole("button", { name: "Read this morning's brief" })).textContent);
  expect(
    within(await brief()).getByRole("heading", { level: 2, name: "Your morning brief" }),
  ).toHaveFocus();
});

it("finishes what slipped yesterday with I did it, and reads the brief aloud with a voice", async () => {
  const slipped = row("Review the pricing page", {
    note: "Moved to",
    at: new Date(2026, 11, 17, 11).toISOString(),
    link: { to: "item", id: "prices" },
  });
  const since = part("brief.since", "Since yesterday", { rows: [slipped] });
  const { done } = jess(routineRun("brief", MORNING, [since]), READS);
  const { queryClient } = renderAt("/today");
  const card = within(await brief());
  expect(card.getByText("Moved to today 11:00")).toBeInTheDocument();
  expect(await card.findByRole("button", { name: /Listen/ })).toBeInTheDocument();
  tap("I did it: Review the pricing page");
  await waitFor(() => {
    expect(done).toEqual(["prices"]);
  });
  await queryClient.invalidateQueries({ queryKey: ["slipped"] });
  await waitFor(() => {
    expect(card.queryByRole("button", { name: /^I did it/ })).toBeNull();
  });
});

it("shows someone else's words, and yours, as text", async () => {
  const html = '<img src="x" onerror="alert(1)">';
  jess(
    routineRun("brief", MORNING, [
      part("brief.answers", "Messages to answer", {
        rows: [row(`Kim: ${html}`, { untrusted: true })],
      }),
      part(null, `Mood ${html}`, { text: `${html} [Open](javascript:alert(1))` }),
    ]),
  );
  renderAt("/today");
  const card = await brief();
  expect(card.querySelector("img")).toBeNull();
  expect(within(card).getByText(`Kim: ${html}`)).toBeInTheDocument();
  expect(within(card).getByRole("heading", { name: `Mood ${html}` })).toBeInTheDocument();
  expect(within(card).queryByRole("link", { name: "Open" })).toBeNull();
});

it("can be read offline, from the device", async () => {
  const { state } = jess(routineRun("brief", MORNING, [MATTERS]));
  const first = renderAt("/today");
  await brief();
  await screen.findByRole("region", { name: "Your day" });
  first.unmount();
  state.offline = true;
  renderAt("/today");
  expect(within(await brief()).getByText("Write the quote")).toBeInTheDocument();
  expect(await screen.findByText(/^You're offline/)).toBeInTheDocument();
});
