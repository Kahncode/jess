// One part of the brief or the wrap (features §10): its rows, each opening its thing, or what a part of your own ended
// with, the question it asked, or why there is nothing.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { Markdown } from "@/components/markdown";
import { Working } from "@/components/progress";
import { written } from "@/lib/markers";
import type { Shown } from "@/routes/inbox/data";
import { emailQuery, pageAt } from "@/routes/inbox/mail-data";
import { PartChat } from "@/routes/routines/part-chat";
import type { PartRow, ShownPart } from "@/routes/routines/runs";
import { useFormat } from "@/shell/format";
import { useUndo } from "@/shell/undo-context";
import { Answers } from "./answers";
import { LinkRow, Section } from "./parts";
import { addressOf, iconOf, wordsOf } from "./routine-rows";

/** What Jess did, with its Undo. */
export function UndoIt({ changeSetId, title }: { changeSetId: string; title: string }) {
  const undo = useUndo();
  const [undone, setUndone] = useState(false);
  if (undone) return <span className="small muted">Undone</span>;
  return (
    <Button
      small
      action="undo"
      aria-label={`Undo: ${title}`}
      onClick={() => void undo(changeSetId).then(setUndone)}
    >
      Undo
    </Button>
  );
}

function EmailRow({ id, row, part }: { id: string; row: PartRow; part: ShownPart }) {
  const format = useFormat();
  const { data } = useQuery(emailQuery(id));
  return <LinkRow {...wordsOf(format, row)} icon={iconOf(part, row)} href={pageAt(data?.link)} />;
}

export interface RowsProps {
  part: ShownPart;
  /** Nothing can be changed: Jess can't be reached. */
  readOnly: boolean;
  /** The buttons of a row, when it has its own. */
  endOf?: ((row: PartRow) => ReactNode) | undefined;
}

export function PartRows({ part, readOnly, endOf }: RowsProps) {
  const format = useFormat();
  return part.rows.map((row, i) => {
    // A run's rows never change
    const key = `${String(i)} ${row.text}`;
    if (row.link?.to === "email")
      return <EmailRow key={key} id={row.link.id} row={row} part={part} />;
    const byJess = row.note === "Done by me" || part.kind === "wrap.began";
    const undo = byJess && !readOnly ? row.undo : null;
    return (
      <LinkRow
        key={key}
        {...wordsOf(format, row)}
        icon={iconOf(part, row)}
        href={addressOf(format, row)}
        end={undo ? <UndoIt changeSetId={undo} title={row.text} /> : endOf?.(row)}
      />
    );
  });
}

/** Of your own: what came of it. */
export function OwnPart({
  runId,
  part,
  cards,
}: {
  runId: string;
  part: ShownPart;
  cards: readonly Shown[];
}) {
  const format = useFormat();
  const { state, text, problem, page, decision_id: asked } = part;
  if (state === "chat") return <PartChat runId={runId} part={part} asks />;
  if (state === "failed" || state === "stopped")
    return (
      <p className="muted">
        {state === "failed" ? (problem ?? "I couldn't do this part.") : "This was stopped."}
      </p>
    );
  const cardsOfIt = cards.filter(({ card }) => card.id === asked);
  if (cardsOfIt.length) return <Answers cards={cardsOfIt} />;
  if (state !== "shown") return <Working words="I'm on it" />;
  return (
    <>
      {text && <Markdown className="read" text={written(format, text)} />}
      {page && (
        <p className="small muted">
          Kept in{" "}
          <a className="link" href={`/brain?open=${encodeURIComponent(page)}`}>
            {(page.split("/").at(-1) ?? page).replace(/\.md$/, "")}
          </a>
        </p>
      )}
    </>
  );
}

export interface PartProps extends RowsProps {
  runId: string;
  /** What waits for an answer: a part of your own may have asked something. */
  cards: readonly Shown[];
}

export function RoutinePart({ runId, cards, ...rows }: PartProps) {
  const { part } = rows;
  if (part.kind === null)
    return (
      <section className="sec own-part" aria-label={part.name}>
        <h2>{part.name}</h2>
        <OwnPart runId={runId} part={part} cards={cards} />
      </section>
    );
  if (part.state === "failed")
    return (
      <Section title={part.name}>
        <p className="muted">I couldn&apos;t put this together.</p>
      </Section>
    );
  return (
    <Section title={part.name}>
      <PartRows {...rows} />
    </Section>
  );
}
