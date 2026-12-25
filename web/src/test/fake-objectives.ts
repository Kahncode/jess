// A stateful stand-in for the weeks' API, over the items of FakeItems: what is chosen for each week, what is suggested,
// and when things are planned.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";
import type { FakeItems } from "@/test/items";

type Planned = Schemas["PlannedTime"];

export class FakeObjectives {
  /** Each week's items, by its first day. */
  readonly chosen = new Map<string, string[]>();
  /** What is suggested, with how many weeks it was chosen for. */
  readonly suggested = new Map<string, number>();
  readonly planned = new Map<string, Planned[]>();

  constructor(private readonly items: FakeItems) {}

  private choose(week: string, ids: string[]) {
    this.chosen.set(week, [...new Set([...(this.chosen.get(week) ?? []), ...ids])]);
    for (const id of ids) this.suggested.delete(id);
  }

  private shown(id: string, weeks: number): Schemas["Chosen"][] {
    const item = this.items.items.get(id);
    if (!item) return [];
    const parent = this.items.items.get(item.parent_id ?? "");
    const ref = parent ? { id: parent.id, title: parent.title } : null;
    return [{ item, parent: ref, weeks_chosen: weeks }];
  }

  private week(week: string): Schemas["WeekView"] {
    const objectives = (this.chosen.get(week) ?? []).flatMap((id) =>
      this.shown(id, 1).map((chosen): Schemas["Objective"] => {
        const done = chosen.item.status === "done";
        const planned = done ? [] : (this.planned.get(id) ?? []);
        const state = done ? "done" : planned.length ? "to_do" : "not_planned";
        return { ...chosen, state, planned };
      }),
    );
    const suggestions = [...this.suggested].flatMap(([id, weeks]) => this.shown(id, weeks));
    return { week, objectives, suggestions };
  }

  private found(week: string, q: string): Schemas["FoundItem"][] {
    return [...this.items.items.values()]
      .filter((item) => item.status !== "done" && item.title.toLowerCase().includes(q))
      .map(({ id, title, due }) => {
        const chosen = this.chosen.get(week)?.includes(id) ?? false;
        return { id, title, due, parent: null, chosen };
      });
  }

  /** The answers for `serve`. */
  routes(): Record<string, Answer> {
    const weekOf = (url: URL) => url.pathname.split("/")[3] ?? "";
    const written = (value: unknown = null) =>
      Response.json({ change_set_id: crypto.randomUUID(), summary: "Done", value });
    return {
      "GET /api/weeks/*/objectives": (url) => Response.json(this.week(weekOf(url))),
      "GET /api/weeks/*/objectives/found": (url) =>
        Response.json(this.found(weekOf(url), url.searchParams.get("q")?.toLowerCase() ?? "")),
      "POST /api/weeks/*/objectives": (url, { body }) => {
        this.choose(weekOf(url), (body as Schemas["Choice"]).item_ids);
        return written();
      },
      "POST /api/weeks/*/objectives/new": (url, { body }) => {
        const made = this.items.make(body as Schemas["NewItem"]);
        this.choose(weekOf(url), [made.id]);
        return written(made);
      },
      "DELETE /api/weeks/*/objectives/*": (url) => {
        const id = url.pathname.split("/")[5];
        const left = (this.chosen.get(weekOf(url)) ?? []).filter((each) => each !== id);
        this.chosen.set(weekOf(url), left);
        return written();
      },
      "POST /api/weeks/*/suggestions": (url, { body }) => {
        const { kept, left } = body as Schemas["Settled"];
        this.choose(weekOf(url), kept);
        for (const id of left) this.suggested.delete(id);
        return written();
      },
    };
  }
}
