// A stateful stand-in for the items API, for the Projects tests: items, their notes with revisions, and finishing with
// open items refused as the API refuses it; how they repeat, their times and reminders (fake-times.ts), and undoing a
// write. What blocks what is in `links`, and every write is recorded in `sent`.

import type { Schemas } from "@/api/client";
import type { Place } from "@/routes/projects/places";
import type { Answer, Sent } from "@/test/fakes";
import { FakeTimes, type TimeWrite } from "@/test/fake-times";

type Item = Schemas["ItemSummary"];
interface Stored extends Item {
  body: string;
  body_revision_id: string | null;
  left_alone: boolean;
  agent_at_work: Schemas["AgentAtWork"] | null;
  jess_at_work: Schemas["JessAtWork"] | null;
  jess_made: Schemas["JessMade"] | null;
  jess_paused_since: string | null;
  place?: Place | null;
  people?: Schemas["NamedPerson"][];
}

export function item(id: string, more: Partial<Stored> = {}): Stored {
  return {
    id,
    title: id,
    space_id: "work",
    parent_id: null,
    preset: "task",
    state: "active",
    status: "not_started",
    priority: null,
    owner: "you",
    done_kind: "finite",
    due: null,
    estimate_min: null,
    took: null,
    mode: null,
    reach_people: false,
    place_id: null,
    splittable: false,
    fixed: false,
    plan_from: null,
    due_at_risk: false,
    time_box_start: null,
    time_box_end: null,
    review_rhythm: null,
    jess_paused: false,
    origin_kind: "you",
    origin_ref: null,
    tainted: false,
    done_at: null,
    created_at: "2026-12-01T00:00:00Z",
    labels: [],
    progress: null,
    next_step: null,
    wait: null,
    occurrence: null,
    planned: null,
    serves: [],
    body: "",
    body_revision_id: null,
    left_alone: false,
    agent_at_work: null,
    jess_at_work: null,
    jess_made: null,
    jess_paused_since: null,
    ...more,
  };
}

const OPEN = new Set(["not_started", "planned", "in_progress", "waiting", "paused"]);
type Named = Pick<Place, "source"> & Partial<Place> & { typed?: string };

export class FakeItems {
  readonly items = new Map<string, Stored>();
  readonly times = new FakeTimes();
  // What each change undoes to: the state before it
  private readonly undoes = new Map<string, () => void>();
  private before: () => void = () => undefined;
  readonly sent: { method: string; path: string; body: unknown }[] = [];
  private made = 0;
  links: { id: string; from: string; to: string }[] = [];
  /** Why the next link is refused: the chain it would close, and the one in it that is in the next. */
  loop: string[] | null = null;
  inNext: string | null = null;
  /** What the people of an item are called, by their ids. */
  readonly names: Record<string, string> = {};

  constructor(items: Stored[] = []) {
    for (const one of items) this.items.set(one.id, one);
  }

  private under(id: string): Stored[] {
    return [...this.items.values()].filter((i) => i.parent_id === id);
  }

  private detail(stored: Stored) {
    const parent = stored.parent_id ? this.items.get(stored.parent_id) : undefined;
    return {
      place: null,
      people: [],
      ...stored,
      parent: parent ? { id: parent.id, title: parent.title } : null,
      children: this.under(stored.id),
      links: this.linksOf(stored.id),
      waits_above: [],
      waits: [],
      log: [],
      repeat: this.times.repeatOf(stored.id),
    };
  }

  private linksOf(id: string): Schemas["LinkOut"][] {
    return this.links.flatMap((link) => {
      const other = this.items.get(link.from === id ? link.to : link.from);
      if (!other || (link.from !== id && link.to !== id)) return [];
      const waiting_on = other.wait && { item_id: other.id, who: other.wait.who };
      const now = { starts_at: null, on_date: null, done_at: other.done_at, waiting_on };
      const item = { id: other.id, title: other.title, status: other.status, ...now };
      const direction = link.from === id ? "to" : "from";
      return [{ id: link.id, kind: "blocks", direction, item }];
    });
  }

  private link(method: string, id: string, body: unknown): Response {
    if (method === "DELETE") {
      this.links = this.links.filter((each) => each.id !== id);
      return this.written(null, "Unlinked");
    }
    const chain = this.loop?.map((each) => ({
      id: each,
      title: this.items.get(each)?.title,
      is_in_next: each === this.inNext,
    }));
    if (chain) return Response.json({ error: "blocks_loop", chain }, { status: 409 });
    const { from_item_id: from, to_item_id: to } = body as Schemas["Link"];
    this.links.push({ id: `link-${String(++this.made)}`, from, to });
    return this.written(null, "Linked");
  }

  /** The item as a list shows it: a repeating one with its current time. */
  private summary(stored: Stored): Stored {
    return { ...stored, occurrence: this.times.currentOf(stored.id) };
  }

  /** Puts the items and their times back as they are now. */
  private snapshot(): () => void {
    const items = structuredClone([...this.items.values()]);
    const times = this.times.snapshot();
    const links = [...this.links];
    return () => {
      this.links = links;
      this.items.clear();
      for (const one of items) this.items.set(one.id, one);
      times();
    };
  }

  /** A write's answer: Undo puts back the state before it. */
  private written(value: unknown, summary = "Done"): Response {
    const id = crypto.randomUUID();
    this.undoes.set(id, this.before);
    return Response.json({ change_set_id: id, summary, value });
  }

  private timed(done: TimeWrite): Response {
    return done instanceof Response ? done : this.written(done.value, done.summary);
  }

  private write(id: string, method: string, action: string, body: unknown): Response {
    const stored = this.items.get(id);
    if (!stored) return new Response(null, { status: 404 });
    const answer = { body } as { body: Record<string, unknown> };
    const timed = this.times.write("items", id, method, action, body);
    if (timed) return this.timed(timed);
    if (method === "POST" && action === "complete" && this.times.finish(id))
      return this.written(this.summary(stored), "Finished");
    if (method === "POST" && action === "complete") {
      const open = this.under(id).filter((i) => OPEN.has(i.status)).length;
      if (open && !answer.body.drop_open)
        return Response.json({ error: "open_items", open }, { status: 409 });
      stored.status = "done";
    }
    if (method === "PUT" && action === "body") {
      if (answer.body.base_revision_id !== stored.body_revision_id)
        return Response.json(
          {
            error: "body_changed",
            yours: answer.body.body,
            current: { body: stored.body, revision_id: stored.body_revision_id },
          },
          { status: 409 },
        );
      this.saveBody(id, answer.body.body as string);
    }
    if (method === "PUT" && action === "people") {
      const { person_ids: ids, reach_people } = answer.body as unknown as Schemas["People"];
      stored.people = ids.map((each) => ({ id: each, name: this.names[each] ?? each }));
      stored.reach_people = reach_people ?? stored.reach_people;
    }
    if (method === "PUT" && action === "place") {
      const { source, name = null, typed, address = "12 Example Street" } = answer.body as Named;
      const words = typed ?? address;
      stored.place = { id: "p-new", source, name, address: words, untrusted: source === "contact" };
    }
    if (action === "bring-up-again") stored.left_alone = false;
    if (method === "PATCH" && action === "") Object.assign(stored, answer.body);
    if (method === "PATCH" && "jess_paused" in answer.body)
      stored.jess_paused_since = stored.jess_paused ? new Date().toISOString() : null;
    if (method === "POST" && action === "wait")
      stored.wait = { ...stored.wait, ...answer.body } as never;
    if (method === "PATCH" && "place_id" in answer.body) stored.place = null;
    return this.written(stored);
  }

  /** The notes saved, as if from elsewhere: a new revision. */
  saveBody(id: string, body: string) {
    const stored = this.items.get(id);
    if (!stored) return;
    stored.body = body;
    stored.body_revision_id = `rev-${String(++this.made)}`;
  }

  /** An item added, by any route that makes one. */
  make(body: Partial<Pick<Stored, "title" | "parent_id">> & { space_id?: string | null }): Stored {
    const id = `new-${String(++this.made)}`;
    const parent = body.parent_id ? this.items.get(body.parent_id) : undefined;
    const made = item(id, { ...body, space_id: parent?.space_id ?? body.space_id ?? "work" });
    this.items.set(id, made);
    return made;
  }

  private create(body: Partial<Stored>): Response {
    const made = this.make(body);
    return this.written(made, `Added "${made.title}"`);
  }

  private answer(method: string, path: string, url: URL, sent: Sent): Response {
    if (method !== "GET") {
      this.sent.push({ method, path, body: sent.body });
      this.before = this.snapshot();
    }
    const [, , scope = "", id = "", action = ""] = path.split("/");
    if (scope === "activity") {
      this.undoes.get(id)?.();
      return this.written(null, "Undone");
    }
    if (scope === "links") return this.link(method, id, sent.body);
    if (scope !== "items")
      return this.timed(
        this.times.write(scope, id, method, action, sent.body) ??
          new Response(null, { status: 404 }),
      );
    if (path === "/api/items" && method === "GET") {
      const statuses = url.searchParams.getAll("status");
      const shown = [...this.items.values()].filter((i) =>
        statuses.length ? statuses.includes(i.status) : i.status !== "dropped",
      );
      return Response.json({ items: shown.map((i) => this.summary(i)), next_offset: null });
    }
    if (method === "GET" && action === "reminders")
      return Response.json(this.times.remindersOf(id));
    // The next dates of a repeat: a test that reads them answers them itself
    if (method === "GET" && action === "repeat") return Response.json([]);
    // When it can happen: a test that shows it answers it itself
    if (action === "can-happen") return new Response(null, { status: 404 });
    if (path === "/api/items") return this.create(sent.body as Partial<Stored>);
    if (method === "GET") {
      const stored = this.items.get(id);
      return stored
        ? Response.json({ ...this.detail(stored), occurrence: this.times.currentOf(id) })
        : new Response(null, { status: 404 });
    }
    return this.write(id, method, action, sent.body);
  }

  /** The answers for `serve`: the items' routes, and what every screen reads. */
  routes(more: Record<string, Answer> = {}): Record<string, Answer> {
    const fixed: Record<string, Answer> = {
      "GET /api/session": () => Response.json({ id: "s" }),
      "GET /api/settings": () => Response.json({ shortcuts: {}, locale: navigator.language }),
      "GET /api/spaces": () =>
        Response.json([
          { id: "work", name: "Work", created_at: "2026-12-01T00:00:00Z" },
          { id: "home", name: "Home", created_at: "2026-12-01T00:00:00Z" },
        ]),
      "GET /api/labels": () => Response.json([]),
      ...more,
    };
    return new Proxy(fixed, {
      get: (target, key: string) => {
        if (key in target) return target[key];
        const [method = "", path = ""] = key.split(" ");
        if (!/^\/api\/(items|links|occurrences|reminders|activity)/.test(path)) return undefined;
        return (url: URL, sent: Sent) => this.answer(method, path, url, sent);
      },
    });
  }
}
