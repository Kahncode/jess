// A Jess that holds one weekly review: each of its writes changes it as the API does. All invented.

import type { Schemas } from "@/api/client";
import { chat, fakeChats, said, you } from "@/test/fake-chats";
import { review as routine } from "@/test/fake-routines";
import { part } from "@/test/fake-runs";
import type { Answer } from "@/test/fakes";
import { item } from "@/test/items";

type Review = Schemas["WeeklyReviewView"];
type Scored = Schemas["LastWeekObjective"];

export const scored = (id: string, how: Scored["how"], more: Partial<Scored> = {}): Scored => ({
  item: item(id),
  parent: null,
  weeks_chosen: 1,
  how,
  found: how,
  done: [],
  left: [],
  times_done: 0,
  worked_on: null,
  planned: [],
  ...more,
});

export const suggested = (
  id: string,
  why: Schemas["WhySuggested"],
  left: number | null = 60,
): Schemas["Suggested"] => ({ item: item(id), parent: null, why, weeks_chosen: 1, left_min: left });

const objective = (each: Schemas["Suggested"]): Schemas["Objective"] => ({
  item: each.item,
  parent: null,
  weeks_chosen: 1,
  planned: [],
  state: "not_planned",
});

export const planRun = (more: Partial<Schemas["PlanRunView"]> = {}): Schemas["PlanRunView"] => ({
  id: "plan",
  kind: "replan",
  status: "planned",
  created_at: "2026-12-18T16:20:00Z",
  finished_at: "2026-12-18T16:20:05Z",
  change_set_id: "planned",
  item_id: null,
  rule_id: null,
  keeps: null,
  place_at: null,
  refusal: null,
  undone: false,
  week: "2026-12-21",
  keep_day: null,
  result: null,
  ...more,
});

export const weeklyReview = (more: Partial<Review> = {}): Review => ({
  id: "r1",
  state: "open",
  week: "2026-12-21",
  last_week: "2026-12-14",
  opened_at: new Date(2026, 11, 18, 16).toISOString(),
  ended_at: null,
  run_id: "run1",
  at_part_id: null,
  parts: [
    { ...part("review.last_week", "Last week"), id: "last" },
    { ...part("review.loose_ends", "Loose ends"), id: "loose" },
    { ...part(null, "Check-in", { state: "chat" }), id: "mood" },
    { ...part("review.objectives", "Next week's objectives"), id: "next" },
    { ...part("review.plan", "Plan my week"), id: "plan" },
  ],
  goals: [],
  objectives: [scored("Quote", "done"), scored("Boiler", "not_touched")],
  loose_ends: [
    {
      id: "q1",
      about: "no_step",
      item: { id: "repairs", title: "Home repairs" },
      parent: null,
      answers: ["wait", "step", "done"],
      answer: null,
      step: null,
      never: null,
      prepared: null,
      goal: null,
    },
  ],
  next_week: {
    week: "2026-12-21",
    objectives: [],
    suggestions: [suggested("Boiler", "not_done"), suggested("Passport", "due", null)],
    kept_min: 0,
    suggested_min: 60,
    free_min: 1080,
  },
  plan: { run: null, did_not_fit: [], titles: {} },
  ...more,
});

/** The Jess that has it, with the chat of its own part. */
export function fakeReview(review: Review | null, more: Record<string, Answer> = {}) {
  const state = { review, refusals: [] as { error: string; [key: string]: unknown }[] };
  const change = (how: (review: Review, path: string[], body: unknown) => Partial<Review>) => {
    const answer: Answer = (url, { method, body }) => {
      chats.writes.push([`${method} ${url.pathname}`, body]);
      const refusal = state.refusals.shift();
      if (refusal) return Response.json({ detail: "", ...refusal }, { status: 409 });
      if (!state.review) return new Response(null, { status: 404 });
      state.review = { ...state.review, ...how(state.review, url.pathname.split("/"), body) };
      return Response.json({ change_set_id: "c1", summary: "Changed", value: state.review });
    };
    return answer;
  };
  const chats = fakeChats(
    {
      chats: {
        mood: chat("mood", { messages: [you("m1", "Check-in"), said("m2", "How was it?")] }),
      },
    },
    {
      "GET /api/routines": () => Response.json([routine()]),
      "GET /api/reviews/latest": () => Response.json(state.review),
      "PUT /api/reviews/r1/at": (_, { body }) => {
        const { part_id: at } = body as { part_id: string };
        if (state.review) state.review = { ...state.review, at_part_id: at };
        return new Response(null, { status: 204 });
      },
      "PUT /api/reviews/r1/last-week/*": change(({ objectives }, path, body) => ({
        objectives: objectives.map((each) =>
          each.item.id === path[5] ? { ...each, how: (body as { how: Scored["how"] }).how } : each,
        ),
      })),
      "POST /api/reviews/r1/questions/*": change(({ loose_ends: all }, path, body) => {
        const { answer, step } = body as Schemas["LooseEndAnswer"];
        const added = step ? { id: "step", title: step } : null;
        return {
          loose_ends: all.map((each) =>
            each.id === path[5] ? { ...each, answer, step: added } : each,
          ),
        };
      }),
      "POST /api/reviews/r1/objectives": change(({ next_week: was }, _, body) => {
        const { kept } = body as { kept: string[] };
        const chosen = was.suggestions.filter((each) => kept.includes(each.item.id));
        return {
          next_week: {
            ...was,
            objectives: [...was.objectives, ...chosen.map(objective)],
            suggestions: [],
          },
        };
      }),
      "POST /api/reviews/r1/plan": () => {
        const block = {
          block_id: "b1",
          item_id: "Boiler",
          title: "Boiler",
          late: false,
          now: {
            starts_at: new Date(2026, 11, 21, 9).toISOString(),
            ends_at: new Date(2026, 11, 21, 10).toISOString(),
          },
          why: {} as Schemas["Why"],
        };
        const result = {
          added: [block],
          moved: [],
          removed: [],
        } as unknown as Schemas["PlanResult"];
        if (state.review)
          state.review = {
            ...state.review,
            plan: { ...state.review.plan, run: planRun({ result }) },
          };
        return Response.json(planRun({ status: "running" }), { status: 202 });
      },
      "POST /api/reviews/r1/done": change(() => ({ state: "done" })),
      "POST /api/routines/runs/run1/parts/mood/chat": () =>
        Response.json({ chat_id: "mood", run_id: null }),
      ...more,
    },
  );
  return { state, chats };
}
