// A stand-in for Jess taking what you add: what it holds, in the order it came, and being out of reach; and for the
// microphone, which a test speaks into.

import { vi } from "vitest";

import type { Schemas } from "@/api/client";
import { type Answer, serve, type Sent } from "@/test/fakes";

type Capture = Schemas["CaptureView"];
type Thing = Schemas["ThingView"];

export const capture = (id: string, more: Partial<Capture> = {}): Capture => ({
  id,
  source: "typed",
  outside: false,
  state: "to_sort",
  text: null,
  media_type: null,
  read_first: false,
  space_id: null,
  project_id: null,
  priority: null,
  label_ids: [],
  item_id: null,
  source_id: null,
  failure: null,
  why: null,
  next_try_at: null,
  created_at: "2026-12-17T08:40:00Z",
  ...more,
});

/** One thing Jess found, added as this item. */
export const added = (item: Partial<Schemas["ItemSummary"]>): Thing =>
  ({ id: "thing", outcome: "added", item, questions: [], reading: {} }) as unknown as Thing;

const PROJECT = { status: "not_started", preset: "project", parent_id: null, labels: [] };

export function fakeCaptures(more: Record<string, Answer> = {}) {
  const state = {
    offline: false,
    signedOut: false,
    /** While set, an add is answered once it resolves. */
    slow: null as Promise<void> | null,
    /** What Jess has, in the order it came. */
    captures: [] as Capture[],
    things: {} as Record<string, Thing[]>,
    /** Each add, as sent. */
    sent: [] as { key: string | null; body: unknown }[],
    /** Every other write: its method and path, then its body. */
    writes: [] as [string, unknown][],
  };
  const take = async (sent: Sent, one: Capture) => {
    if (state.offline) throw new TypeError("Failed to fetch");
    if (state.signedOut) return Response.json({ error: "signed_out" }, { status: 401 });
    state.sent.push({ key: sent.headers.get("Idempotency-Key"), body: sent.body });
    await state.slow;
    if (!state.captures.some(({ id }) => id === one.id)) state.captures.push(one);
    return Response.json({ change_set_id: null, summary: null, value: one });
  };
  const idOf = (url: URL) => url.pathname.split("/")[3] ?? "";
  const change =
    (act: (id: string, body: unknown) => void): Answer =>
    (url, { method, body }) => {
      state.writes.push([`${method} ${url.pathname}`, body]);
      act(idOf(url), body);
      return Response.json({ change_set_id: null, summary: null, value: null });
    };
  serve({
    "GET /api/session": () => {
      if (state.offline) throw new TypeError("Failed to fetch");
      return state.signedOut
        ? Response.json({ error: "signed_out" }, { status: 401 })
        : Response.json({ id: "s1" });
    },
    "GET /api/settings": () => Response.json({ shortcuts: {}, locale: "en-GB" }),
    "GET /api/spaces": () => Response.json([{ id: "personal", name: "Personal" }]),
    "GET /api/labels": () => Response.json([{ id: "health", name: "Health", state: "active" }]),
    "GET /api/items": () =>
      Response.json({
        items: [
          { ...PROJECT, id: "repairs", title: "Home repairs" },
          { ...PROJECT, id: "taxes", title: "Taxes 2026" },
        ],
        next_offset: null,
      }),
    "GET /api/captures": () => Response.json(state.captures.filter((c) => c.state !== "sorted")),
    "POST /api/captures": (_, sent) => {
      const body = sent.body as { id: string; source: Capture["source"]; text: string };
      return take(sent, capture(body.id, { source: body.source, text: body.text }));
    },
    "POST /api/captures/*/file": (url, sent) => {
      const source = url.searchParams.get("source") as Capture["source"];
      const read_first = url.searchParams.get("read_first") === "true";
      const media_type = sent.headers.get("Content-Type");
      const id = idOf(url);
      if (source === "file")
        return take(sent, capture(id, { source, state: "sorted", source_id: `source-${id}` }));
      const waits = source === "voice" ? "waiting" : "to_sort";
      return take(sent, capture(id, { source, read_first, media_type, state: waits }));
    },
    "GET /api/captures/*/review": (url) => {
      const found = state.captures.find(({ id }) => id === idOf(url));
      return found
        ? Response.json({
            capture: found,
            change_set_id: null,
            things: state.things[found.id] ?? [],
          })
        : Response.json({ error: "not_found" }, { status: 404 });
    },
    "PUT /api/captures/*/text": change((id, body) => {
      Object.assign(state.captures.find((c) => c.id === id) ?? {}, body, { state: "to_sort" });
    }),
    "POST /api/captures/*/try": change(() => undefined),
    "DELETE /api/captures/*": change((id) => {
      state.captures = state.captures.filter((c) => c.id !== id);
    }),
    ...more,
  });
  return state;
}

/** The microphone: `speak` is the next piece heard, `cut` another app taking it; `asked` counts the times it was opened. */
export function fakeMicrophone(refused?: string) {
  const mic = {
    asked: 0,
    /** While set, it opens once this resolves. */
    slow: null as Promise<void> | null,
    cut: (): void => {
      throw new Error("Nothing records");
    },
    speak: (words: string): void => {
      throw new Error(`Nothing records "${words}"`);
    },
  };
  class FakeRecorder extends EventTarget {
    static isTypeSupported = (type: string) => type.startsWith("audio/webm");
    state = "inactive";
    mimeType = "audio/webm;codecs=opus";
    start() {
      this.state = "recording";
      mic.cut = () => {
        this.stop();
      };
      mic.speak = (words) => {
        const data = { size: words.length, arrayBuffer: () => bytes(words) };
        this.dispatchEvent(Object.assign(new Event("dataavailable"), { data }));
      };
    }
    stop() {
      this.state = "inactive";
      queueMicrotask(() => this.dispatchEvent(new Event("stop")));
    }
  }
  const bytes = (words: string) => Promise.resolve(new TextEncoder().encode(words).buffer);
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  const getUserMedia = async () => {
    mic.asked++;
    await mic.slow;
    if (refused) throw new DOMException("No", refused);
    return { getTracks: () => [{ stop: () => undefined }] };
  };
  Object.defineProperty(navigator, "mediaDevices", {
    value: { getUserMedia },
    configurable: true,
  });
  return mic;
}
