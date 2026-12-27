// Beside a question about what you added (daily-1-items.js, "The party or the market?"): what was said, with the words
// it is about marked, and what is already sorted; beside what was found in outside material, each thing and its source.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { Line, Lines, Outside, Warning } from "@/components/surfaces";
import {
  becameWords,
  isProposed,
  isSettled,
  nameOf,
  saidIn,
  sourceLine,
  type Thing,
} from "@/routes/added/words";
import { saidTitle } from "@/routes/added/found-words";
import { NothingToDo, Quotes } from "@/routes/added/said";
import { useReviewWrites } from "@/routes/added/use-review";
import { Part } from "@/routes/inbox/beside";
import { type Card, isFound } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { type Review, reviewQuery } from "@/shell/adding/queries";
import { useAround } from "@/shell/adding/use-around";
import type { Around } from "@/shell/adding/words";
import { useFormat } from "@/shell/format";

/** The text, with the first place each of these words is said in bold. */
function Marked({ text, said }: { text: string; said: string }) {
  const at = text.toLowerCase().indexOf(said.toLowerCase());
  if (at < 0 || !said || said.length >= text.length) return text;
  return (
    <>
      {text.slice(0, at)}
      <b>{text.slice(at, at + said.length)}</b>
      {text.slice(at + said.length)}
    </>
  );
}

function List({
  title,
  things,
  words,
}: {
  title: string;
  things: readonly Thing[];
  words: (thing: Thing, around: Around) => string;
}) {
  const around = useAround();
  if (!things.length) return null;
  return (
    <Part title={title}>
      <Lines>
        {things.map((thing) => (
          <Line key={thing.id} main={nameOf(thing)} note={words(thing, around)} />
        ))}
      </Lines>
    </Part>
  );
}

function Beside({ review, said }: { review: Review; said: string[] }) {
  const format = useFormat();
  const { capture, things } = review;
  const [about = ""] = said;
  return (
    <>
      <Part title={capture.outside ? "Where it comes from" : "What you said"}>
        <Outside source={sourceLine(format, capture)}>
          <p className="note-text">
            <Marked text={saidIn(review)} said={said.length === 1 ? about : ""} />
          </p>
        </Outside>
      </Part>
      <List title="Already sorted" things={things.filter(isSettled)} words={becameWords} />
      <p className="small">
        <Link className="link" to="/added/$captureId" params={{ captureId: capture.id }}>
          See all of it
        </Link>
      </p>
    </>
  );
}

/** Beside what was found in a file or a thread: the words it comes from, and what it made nothing of. */
function Said({ review }: { review: Review }) {
  const writes = useReviewWrites(review.capture.id);
  const proposed = review.things.filter(isProposed);
  return (
    <>
      <Part title={saidTitle(proposed)}>
        <Quotes things={proposed} />
      </Part>
      {writes.refused && <Warning>{writes.refused}</Warning>}
      <NothingToDo things={review.things} writes={writes} />
    </>
  );
}

/** Beside the card open, when it is about something you added. */
export function AddedAside({ card }: { card: Card }) {
  const beside = besideOf(card, "capture");
  const { data } = useQuery({
    ...reviewQuery(beside?.capture_id ?? ""),
    enabled: beside !== undefined,
  });
  if (!beside || !data) return null;
  return (
    <aside className="inbox-aside">
      {isFound(card) && data.things.some((thing) => isProposed(thing) && thing.passage) ? (
        <Said review={data} />
      ) : (
        <Beside review={data} said={beside.said} />
      )}
    </aside>
  );
}
