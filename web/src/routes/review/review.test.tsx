import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { fakeReview, planRun, scored, weeklyReview } from "@/test/fake-weekly-review";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();
beforeEach(() => {
  localStorage.clear();
  vi.setSystemTime(new Date(2026, 11, 18, 16, 10));
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
});

const part = (name: string) => screen.findByRole("heading", { level: 2, name });
const button = (name: RegExp | string) => screen.findByRole("button", { name });

it("goes through the week one part at a time, to a planned week", async () => {
  const { state, chats } = fakeReview(weeklyReview());
  renderAt("/review");
  await part("1 of 2 done");

  tap("Change what I say about Boiler");
  tap("Partly done");
  await screen.findByText("What was left out: 1 partly done.");

  tap("Go on to loose ends");
  await waitFor(async () => {
    expect(await part("Loose ends")).toHaveFocus();
  });
  tap("Add a next step");
  fireEvent.change(await screen.findByLabelText("The next step"), {
    target: { value: "Ask for two quotes" },
  });
  tap("Save");
  expect(await screen.findByText('Next is "Ask for two quotes"')).toBeInTheDocument();

  // Your own part is a chat in its place: Jess speaks first
  tap("Go on to check-in");
  await part("Check-in");
  expect(await screen.findByText("How was it?")).toBeInTheDocument();
  expect(screen.queryByText("Check-in", { selector: ".said" })).toBeNull();
  // Nothing here would show how bringing files over goes
  expect(screen.queryByRole("button", { name: "Bring files over" })).toBeNull();
  const field = screen.getByRole("textbox", { name: "Your answer" });
  fireEvent.change(field, { target: { value: "Busy but good" } });
  fireEvent.submit(field);
  await waitFor(() => {
    expect(chats.writes.map(([write]) => write)).toContain("POST /api/chats/mood/messages");
  });

  tap("Go on to next week's objectives");
  await part("Next week's objectives");
  expect(screen.getByText(/They take about 1 h of the 18 h free/)).toBeInTheDocument();
  tap("Keep Passport");
  // The forward button, after the part's own in the list of parts
  const [, forward] = screen.getAllByRole("button", { name: /^Plan my week/ });
  if (forward) fireEvent.click(forward);
  await part("Next week is planned");
  expect(chats.writes).toContainEqual([
    "POST /api/reviews/r1/objectives",
    { kept: ["Boiler"], left: ["Passport"] },
  ]);
  expect(screen.getByText("Boiler 09:00")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Undo the plan" })).toBeInTheDocument();

  tap("Finish the review");
  const over = await screen.findByRole("group", { name: "That's the week." });
  await waitFor(() => {
    expect(over).toHaveFocus();
  });
  expect(over).toHaveTextContent("Next week is planned. The next review is today at 16:00.");
  expect(state.review?.state).toBe("done");
});

it("shows the part you left, with what you answered and unticked, when you come back", async () => {
  fakeReview(weeklyReview({ at_part_id: "loose" }));
  const first = renderAt("/review");
  await part("Loose ends");
  tap("I'll wait");
  await screen.findByRole("group", { name: "What comes next for Home repairs?" });
  tap(/^Next week's objectives/);
  fireEvent.click(await button("Keep Boiler"));
  first.unmount();

  renderAt("/review");
  await part("Next week's objectives");
  expect(screen.getByRole("button", { name: "Keep Boiler" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  // Any part opens again
  tap(/^Loose ends/);
  const said = await screen.findByRole("group", { name: "What comes next for Home repairs?" });
  expect(said).toHaveTextContent("I'll wait");
});

it("says what is ready and what is left for you on what you never get to", async () => {
  const passport = { id: "passport", title: "Renew the passport" };
  const [asked] = weeklyReview().loose_ends;
  if (!asked) throw new Error("It has a loose end");
  const prepared = {
    ready: ["fill in the form"],
    left: ["Take the photo", "Sign the form"].map((title) => ({ id: title, title })),
    untrusted: false,
  };
  const loose = { ...asked, about: "never" as const, item: passport, prepared };
  fakeReview(weeklyReview({ at_part_id: "loose", loose_ends: [loose] }));
  renderAt("/review");
  await screen.findByText(
    "Done by me: fill in the form. Left for you: Take the photo, Sign the form.",
  );
});

it("asks for a number only you know, and sends it as one", async () => {
  const [loose] = weeklyReview().loose_ends;
  const goal = { value: 200, measure: { name: "Saved" } } as Schemas["GoalNumber"];
  const asked = {
    ...loose,
    about: "number",
    item: { id: "house", title: "Save for a house" },
    answers: ["said", "wait"],
    goal,
  } as Schemas["QuestionView"];
  const { chats } = fakeReview(weeklyReview({ objectives: [], loose_ends: [asked] }));
  renderAt("/review");
  await part("Loose ends");
  expect(screen.getByText("One number only you know.")).toBeInTheDocument();
  expect(screen.getByText("Save for a house: where is Saved now?")).toBeInTheDocument();

  const save = async (value: string) => {
    fireEvent.click(await screen.findByRole("button", { name: "Tell you the number" }));
    fireEvent.change(await screen.findByLabelText("The number"), { target: { value } });
    tap("Save");
  };
  await save("a lot");
  expect(await screen.findByText("That isn't a number.")).toBeInTheDocument();
  await save("1 200,5");
  expect(await screen.findByText("It is at 200")).toBeInTheDocument();
  expect(chats.writes).toEqual([
    ["POST /api/reviews/r1/questions/q1", { answer: "said", value: 1200.5 }],
  ]);
});

it("keeps the focus on the plan's title while it runs, and once it is written", async () => {
  let answer: (() => void) | undefined;
  const asked = new Promise<void>((resolve) => {
    answer = resolve;
  });
  const { state } = fakeReview(weeklyReview({ at_part_id: "next" }), {
    "POST /api/reviews/r1/plan": async () => {
      await asked;
      const run = planRun({ status: "running" });
      if (state.review) state.review = { ...state.review, plan: { ...state.review.plan, run } };
      return Response.json(run, { status: 202 });
    },
  });
  const { queryClient } = renderAt("/review");
  await part("Next week's objectives");
  const [, forward] = screen.getAllByRole("button", { name: /^Plan my week/ });
  if (forward) fireEvent.click(forward);
  await waitFor(async () => {
    expect(await part("Plan my week")).toHaveFocus();
  });
  answer?.();
  await screen.findByText("Planning next week");
  expect(await part("Plan my week")).toHaveFocus();

  if (state.review)
    state.review = { ...state.review, plan: { ...state.review.plan, run: planRun() } };
  await queryClient.invalidateQueries();
  expect(await part("Next week is planned")).toHaveFocus();
});

it.each([
  { from: "next", sent: ["objectives", "plan"] },
  // Never shown, so not chosen
  { from: "last", sent: ["plan"] },
])("settles what $from showed before planning from the list of parts", async ({ from, sent }) => {
  const posts: string[] = [];
  const { state, chats } = fakeReview(weeklyReview({ at_part_id: from }), {
    "POST /api/reviews/r1/plan": () => {
      posts.push(...chats.writes.map(([write]) => write.split("/").at(-1) ?? ""), "plan");
      if (state.review)
        state.review = { ...state.review, plan: { ...state.review.plan, run: planRun() } };
      return Response.json(planRun(), { status: 202 });
    },
  });
  renderAt("/review");
  fireEvent.click(
    within(await screen.findByRole("navigation", { name: "Parts of the review" })).getByRole(
      "button",
      { name: /^Plan my week/ },
    ),
  );
  fireEvent.click(await button("Plan next week"));
  await part("Next week is planned");
  expect(posts).toEqual(sent);
});

it("stays on the part you went to when Jess couldn't note it", async () => {
  const { state } = fakeReview(weeklyReview(), {
    "PUT /api/reviews/r1/at": () => Response.json({ detail: "" }, { status: 409 }),
  });
  const { queryClient } = renderAt("/review");
  await part("1 of 2 done");
  tap("Go on to loose ends");
  await part("Loose ends");
  if (state.review) state.review = { ...state.review, objectives: [scored("Quote", "done")] };
  await queryClient.invalidateQueries();
  // Read again, and still there
  await screen.findByText("1 of 1 done");
  expect(await part("Loose ends")).toBeInTheDocument();
});

it("leaves out a part with nothing to say, and says why a change was refused", async () => {
  const { state } = fakeReview(
    weeklyReview({ loose_ends: [], objectives: [scored("Quote", "partly_done")] }),
  );
  renderAt("/review");
  await part("0 of 1 done");
  const steps = screen.getByRole("navigation", { name: "Parts of the review" });
  expect(within(steps).queryByRole("button", { name: /Loose ends/ })).toBeNull();
  state.refusals.push({ error: "open_items", open: 2 });
  tap("Change what I say about Quote");
  tap("Done");
  await screen.findByText("2 tasks under it are still open, so it isn't done yet.");
});

const CARD = card(
  "review",
  {
    template: "choose",
    title: "Your weekly review is ready",
    line: "Last week, then the next one.",
    options: [
      { key: "start", label: "Start the review", suggested: true },
      { key: "skip", label: "Skip this week", suggested: false },
    ],
  },
  { kind: "reviews.weekly" },
);

it("opens from its card, which stays, or is skipped from it", async () => {
  const { state } = fakeJess([CARD], {
    "GET /api/reviews/latest": () => Response.json(weeklyReview()),
  });
  const { router } = renderAt("/inbox");
  expect(await screen.findByText("What is in it")).toBeInTheDocument();
  tap(/^Start the review/);
  await part("1 of 2 done");
  expect(router.state.location.pathname).toBe("/review");
  expect(state.posted).toEqual([]);

  await router.navigate({ to: "/inbox" });
  fireEvent.click(await button(/^Skip this week/));
  await waitFor(() => {
    expect(state.posted.map(({ body }) => body.answer)).toEqual([
      { template: "choose", option: "skip" },
    ]);
  });
});
