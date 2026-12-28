// What Jess made of a note, for tests: its things, their questions, which are the Inbox's cards too, and what is done
// about them. An answer settles its thing, wherever it is given.

import type { Schemas } from "@/api/client";
import { capture, fakeCaptures } from "@/test/fake-captures";
import { type Answer } from "@/test/fakes";
import { card } from "@/test/fake-jess";
import { item } from "@/test/items";

type Thing = Schemas["ThingView"];
type Reading = Schemas["Reading"];

export const NOTE =
  "Book the train for ski week. Ask Marta about the invoice again. And the thing for Saturday.";

export function thing(
  id: string,
  title: string,
  outcome: Thing["outcome"],
  reading: Partial<Reading> = {},
): Thing {
  const isItem = outcome === "added" || outcome === "matched" || outcome === "asked";
  return {
    id,
    outcome,
    reading: { what: "task", title, said: title, ...reading } as Reading,
    item: isItem ? item(`item-${id}`, { title, estimate_min: reading.estimate_min ?? null }) : null,
    questions: [],
    passage: null,
    project_id: reading.project_id ?? null,
  };
}

/** Its question, decided by Friday 18/12. */
export function asking(of: Thing, title: string, answers: string[]): Thing {
  const options = answers.map((label, i) => ({ key: String(i), label, suggested: false }));
  const question = card(
    `ask-${of.id}`,
    { template: "choose", title, line: null, options },
    {
      kind: "captures.question",
      matter_key: `capture_thing:${of.id}:0`,
      decide_by: "2026-12-18T17:00:00Z",
      beside: {
        kind: "capture",
        capture_id: "note",
        outside: false,
        thread: false,
        projects: 0,
        said: [of.reading.said],
      },
    },
  );
  return { ...of, questions: [question] };
}

export function fakeReview(
  things: Thing[],
  given: Partial<Schemas["CaptureView"]> = {},
  more: Record<string, Answer> = {},
) {
  const it = capture("note", { source: "voice", state: "sorted", text: NOTE, ...given });
  const written = (value: unknown, summary = "Done") =>
    Response.json({ change_set_id: "c", summary, value });
  const review = () => ({
    capture: it,
    change_set_id: it.state === "sorted" ? "sorted" : null,
    things: jess.things.note ?? [],
  });
  const change = (act: (each: Thing) => Thing) => {
    jess.things.note = (jess.things.note ?? []).map(act);
  };
  const cardsOf = () => (jess.things.note ?? []).flatMap(({ questions }) => questions);
  const idAt = (url: URL, at: number) => url.pathname.split("/")[at] ?? "";
  const settle =
    (outcome: Thing["outcome"]): Answer =>
    (url, { body }) => {
      const { thing_ids: ids, skipped_ids: skipped = [] } = body as {
        thing_ids: string[] | null;
        skipped_ids?: string[];
      };
      jess.writes.push([`POST ${url.pathname}`, body]);
      change((each) => {
        if (each.outcome !== "proposed") return each;
        if (skipped.includes(each.id)) return { ...each, outcome: "skipped" };
        return (ids?.includes(each.id) ?? true)
          ? thing(each.id, each.reading.title, outcome)
          : each;
      });
      return written(review());
    };
  const jess = fakeCaptures({
    "GET /api/decisions": () => {
      const asked = cardsOf();
      return Response.json({
        today: [],
        this_week: asked.filter(({ decide_by }) => decide_by),
        no_rush: asked.filter(({ decide_by }) => !decide_by),
      });
    },
    "POST /api/decisions/*/answer": (url, { body }) => {
      jess.writes.push([`POST ${url.pathname}`, body]);
      const id = idAt(url, 3);
      const answered = cardsOf().find((each) => each.id === id);
      change((each) =>
        each.questions.some((question) => question.id === id)
          ? { ...each, outcome: "added", questions: [] }
          : each,
      );
      const summary = "Answered";
      return written({ card: { ...answered, state: "answered" }, summary }, summary);
    },
    "POST /api/decisions/*/dismiss": (url) => {
      const id = idAt(url, 3);
      const later = (one: Schemas["DecisionView"]) =>
        one.id === id ? { ...one, decide_by: null, version: one.version + 1 } : one;
      change((each) => ({ ...each, questions: each.questions.map(later) }));
      return written(cardsOf().find((each) => each.id === id));
    },
    "POST /api/captures/*/accept": settle("added"),
    "POST /api/captures/*/skip": settle("skipped"),
    "POST /api/captures/*/undo": (url) => {
      jess.writes.push([`POST ${url.pathname}`, null]);
      it.state = "undone";
      jess.things.note = [];
      return written(review());
    },
    "PATCH /api/captures/*/things/*": (url, { body }) => {
      jess.writes.push([`PATCH ${url.pathname}`, body]);
      return written(review());
    },
    ...more,
    "GET /api/captures/*/review": () => Response.json(review()),
  });
  jess.captures.push(it);
  jess.things.note = things;
  return { jess, it };
}
