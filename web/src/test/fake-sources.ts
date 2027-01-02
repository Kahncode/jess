// A stand-in for the sources Jess has, for tests: a document of as many passages as asked, given a hundred at a time.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type Source = Schemas["SourceText"];

export const source = (id: string, more: Partial<Source> = {}): Source => ({
  id,
  kind: "document",
  name: "The move.pdf",
  media_type: "application/pdf",
  size_bytes: 2_400_000,
  linked: false,
  space_id: null,
  state: "ready",
  failure: null,
  why: null,
  next_try_at: null,
  created_at: "2026-12-17T08:40:00Z",
  going_through: null,
  link: null,
  passages: [],
  next_position: null,
  ...more,
});

/** Its passages, one a page. */
export const pages = (texts: string[]): Schemas["PassageView"][] =>
  texts.map((text, position) => ({
    id: `passage-${String(position)}`,
    position,
    label: `Page ${String(position + 1)}`,
    start: position * 2000,
    end: position * 2000 + text.length,
    text,
  }));

/** `/api/sources/*`: as Jess gives it, from the position asked. */
export const readsSource =
  (found: () => Source | null): Answer =>
  (url) => {
    const all = found();
    if (!all) return Response.json({ error: "not_found" }, { status: 404 });
    const from = Number(url.searchParams.get("position") ?? 0);
    const passages = all.passages.slice(from, from + 100);
    const next_position = from + 100 < all.passages.length ? from + 100 : null;
    return Response.json({ ...all, passages, next_position });
  };
