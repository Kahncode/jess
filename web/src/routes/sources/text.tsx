// The text of a source, a hundred passages at a time from the one asked for, so that a long document opens at its place.
// Every word of it is someone else's: React's text, never HTML nor Markdown.

import { useQueries } from "@tanstack/react-query";
import { Fragment, useEffect, useRef, useState } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { partOf, PASSAGES, sourceQuery } from "@/routes/sources/data";
import { labelWords } from "@/routes/sources/words";
import { useFormat } from "@/shell/format";

type Passage = Schemas["PassageView"];

/** Those with the same place, one after the other: a heading for each place, and the passages' text under it. */
function placesOf(passages: readonly Passage[]): Passage[][] {
  const places: Passage[][] = [];
  for (const each of passages) {
    const last = places.at(-1);
    if (last?.[0]?.label === each.label) last.push(each);
    else places.push([each]);
  }
  return places;
}

/** The passage asked for: marked, brought into sight and given the focus, once. */
function Marked({ text }: { text: string }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView({ block: "center" });
    ref.current?.focus({ preventScroll: true });
  }, []);
  return (
    <mark ref={ref} tabIndex={-1} className="passage">
      {text}
    </mark>
  );
}

export function PassagesText({
  id,
  passage,
  excerpts,
}: {
  id: string;
  passage: number | undefined;
  /** Its passages are excerpts, not all of its text: what was between them isn't there. */
  excerpts: boolean;
}) {
  const format = useFormat();
  const first = partOf(passage ?? 0);
  const [parts, setParts] = useState([first]);
  const read = useQueries({ queries: parts.map((from) => sourceQuery(id, from)) });
  const passages = read.flatMap(({ data }) => data?.passages ?? []);
  const from = parts[0] ?? 0;
  const next = read.at(-1)?.data?.next_position ?? null;
  const failed = read.some(({ data, error }) => error && !data);
  const missing =
    passage !== undefined &&
    read[parts.indexOf(first)]?.data &&
    !passages.some(({ position }) => position === passage);
  return (
    <section className="page read" aria-label="Its text">
      {missing && <p className="muted">This passage isn&apos;t in it any more.</p>}
      {from > 0 && (
        <div>
          <Button
            action="show"
            onClick={() => {
              setParts([Math.max(0, from - PASSAGES), ...parts]);
            }}
          >
            Show what comes before
          </Button>
        </div>
      )}
      {placesOf(passages).map((place) => (
        <section key={place[0]?.id} className="sec">
          {place[0]?.label && <h2>{labelWords(format, place[0].label)}</h2>}
          <p className="note-text">
            {place.map((each, i) => (
              <Fragment key={each.id}>
                {i > 0 && (excerpts || each.start > (place[i - 1]?.end ?? 0)) && "\n\n"}
                {each.position === passage ? <Marked text={each.text} /> : each.text}
              </Fragment>
            ))}
          </p>
        </section>
      ))}
      {failed && <p className="muted">I couldn&apos;t read this part of it.</p>}
      {next !== null && (
        <div>
          <Button
            action="show"
            onClick={() => {
              setParts([...parts, next]);
            }}
          >
            Show more
          </Button>
        </div>
      )}
    </section>
  );
}
