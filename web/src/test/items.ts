// A stateful stand-in for the items API, for the Projects tests: items, their notes with revisions, and finishing with
// open items refused as the API refuses it. Every write is recorded in `sent`.

import type { Schemas } from "@/api/client";
import type { Answer, Sent } from "@/test/fakes";

type Item = Schemas["ItemSummary"];
interface Stored extends Item {
  body: string;
  body_revision_id: string | null;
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
    mode: null,
    place_id: null,
    splittable: false,
    fixed: false,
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
    wait: null,
    occurrence: null,
    body: "",
    body_revision_id: null,
    ...more,
  };
}

const OPEN = new Set(["not_started", "planned", "in_progress", "waiting", "paused"]);
const written = (value: unknown, summary = "Done") =>
  Response.json({ change_set_id: crypto.randomUUID(), summary, value });

export class FakeItems {
  readonly items = new Map<string, Stored>();
  readonly sent: { method: string; path: string; body: unknown }[] = [];
  private made = 0;

  constructor(items: Stored[] = []) {
    for (const one of items) this.items.set(one.id, one);
  }

  private under(id: string): Stored[] {
    return [...this.items.values()].filter((i) => i.parent_id === id);
  }

  private detail(stored: Stored) {
    const parent = stored.parent_id ? this.items.get(stored.parent_id) : undefined;
    return {
      ...stored,
      parent: parent ? { id: parent.id, title: parent.title } : null,
      children: this.under(stored.id),
      links: [],
      waits: [],
      log: [],
      repeat: { series: null, occurrences: [] },
    };
  }

  private write(id: string, method: string, action: string, body: unknown): Response {
    const stored = this.items.get(id);
    if (!stored) return new Response(null, { status: 404 });
    const answer = { body } as { body: Record<string, unknown> };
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
    if (method === "PATCH" && action === "") Object.assign(stored, answer.body);
    return written(stored);
  }

  /** The notes saved, as if from elsewhere: a new revision. */
  saveBody(id: string, body: string) {
    const stored = this.items.get(id);
    if (!stored) return;
    stored.body = body;
    stored.body_revision_id = `rev-${String(++this.made)}`;
  }

  private create(body: Partial<Stored>): Response {
    const id = `new-${String(++this.made)}`;
    const parent = body.parent_id ? this.items.get(body.parent_id) : undefined;
    const made = item(id, { ...body, space_id: parent?.space_id ?? body.space_id ?? "work" });
    this.items.set(id, made);
    return written(made, `Added "${made.title}"`);
  }

  private answer(method: string, path: string, url: URL, sent: Sent): Response {
    if (method !== "GET") this.sent.push({ method, path, body: sent.body });
    const [, , , id = "", action = ""] = path.split("/");
    if (path === "/api/items" && method === "GET") {
      const statuses = url.searchParams.getAll("status");
      const shown = [...this.items.values()].filter((i) =>
        statuses.length ? statuses.includes(i.status) : i.status !== "dropped",
      );
      return Response.json({ items: shown, next_offset: null });
    }
    if (path === "/api/items") return this.create(sent.body as Partial<Stored>);
    if (method === "GET") {
      const stored = this.items.get(id);
      return stored ? Response.json(this.detail(stored)) : new Response(null, { status: 404 });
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
        if (!path.startsWith("/api/items")) return undefined;
        return (url: URL, sent: Sent) => this.answer(method, path, url, sent);
      },
    });
  }
}
