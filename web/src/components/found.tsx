// What Jess found in outside material (daily-1-mail.js, What a thread holds; daily-5-capture.js, Shared from Android): each
// thing with Skip, by project, and all with one Keep that counts them. Nothing of it is added before.

import { Fragment, type ReactNode, type Ref, useId, useState } from "react";

import { Button } from "@/components/button";
import { rubOut, strikeOut } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

export interface FoundThing {
  id: string;
  name: string;
  /** What it would become: "Task · 5 min", "A fact, Marta says so". */
  became: string;
  /** A link to where it was said. */
  at?: ReactNode;
}

export interface FoundGroup {
  id: string;
  /** Its project. Left out when there is nothing to tell apart. */
  label?: string | undefined;
  things: FoundThing[];
}

export interface FoundProps {
  thing: FoundThing;
  skipped: boolean;
  /** Left out by Jess, which isn't a skip of yours: not struck, and Keep takes it back. */
  left?: boolean | undefined;
  /** Left out when it can't be kept. */
  onToggle?: (() => void) | undefined;
}

/** One thing found, with its Skip, or its Keep once it is out. */
export function Found({ thing: { name, became, at }, skipped, left, onToggle }: FoundProps) {
  const { ref } = useDrawn<HTMLDivElement, boolean>(skipped, (marks, row, was) => {
    if (skipped) strikeOut(marks, row);
    else if (was) rubOut(marks, row);
  });
  const out = skipped || left;
  return (
    <div ref={ref} className="captured" role="listitem" data-skipped={skipped ? "" : undefined}>
      <span className="text">
        <span>
          <span className="name">{name}</span>
        </span>
        <span className="small muted">
          {became}
          {at && became && " · "}
          {at}
        </span>
      </span>
      {onToggle && (
        <Button
          action={out ? "confirm" : "skip"}
          small
          aria-label={`${out ? "Keep" : "Skip"} ${name}`}
          onClick={onToggle}
        >
          {out ? "Keep" : "Skip"}
        </Button>
      )}
    </div>
  );
}

export interface FoundCardProps {
  /** The question, and the line under it, where the page doesn't say them. */
  title?: string | undefined;
  note?: string | undefined;
  groups: FoundGroup[];
  /** Those to add, and those left out. */
  onKeep: (kept: string[], skipped: string[]) => void;
  onDiscard: () => void;
  /** Leaving all of it out: "Skip all", or "Discard" when left out. */
  discard?: string | undefined;
  busy?: boolean | undefined;
  /** The keys of Keep and of leaving all out. */
  shortcuts?: (string | undefined)[] | undefined;
  /** The answer given, while it is marked (use-answer.ts). */
  chosen?: "keep" | "discard" | null | undefined;
  card?: Ref<HTMLElement> | undefined;
  /** Under its answers. */
  foot?: ReactNode;
}

export function FoundCard(props: FoundCardProps) {
  const { title, note, groups, onKeep, onDiscard, busy, chosen, card } = props;
  const { discard = "Discard", shortcuts = [] } = props;
  const heading = useId();
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(new Set());
  const ids = groups.flatMap(({ things }) => things.map(({ id }) => id));
  const kept = ids.filter((id) => !skipped.has(id));
  const toggle = (id: string) => {
    const next = new Set(skipped);
    if (!next.delete(id)) next.add(id);
    setSkipped(next);
  };
  const mark = (answer: "keep" | "discard") => (chosen === answer ? "" : undefined);
  return (
    <section
      ref={card}
      className="card found"
      {...(title ? { "aria-labelledby": heading } : { "aria-label": "What I found" })}
    >
      {title && (
        <div>
          <h3 id={heading}>{title}</h3>
          {note && <p className="muted">{note}</p>}
        </div>
      )}
      <div>
        {groups.map(({ id, label, things }) => (
          <Fragment key={id}>
            {label && <p className="label">{label}</p>}
            <div role="list" aria-label={label ?? "What I found"}>
              {things.map((thing) => (
                <Found
                  key={thing.id}
                  thing={thing}
                  skipped={skipped.has(thing.id)}
                  onToggle={() => {
                    toggle(thing.id);
                  }}
                />
              ))}
            </div>
          </Fragment>
        ))}
      </div>
      <div className="flex flex-wrap gap-2" data-answering={chosen ? "" : undefined}>
        <Button
          action="confirm"
          variant="primary"
          disabled={!kept.length}
          aria-disabled={busy}
          data-chosen={mark("keep")}
          onClick={() => {
            onKeep(
              kept,
              ids.filter((id) => skipped.has(id)),
            );
          }}
        >
          <span>
            Keep <span className="num">{kept.length}</span>
          </span>
          {shortcuts[0] && <kbd>{shortcuts[0]}</kbd>}
        </Button>
        <Button
          action={props.discard ? "skip" : "close"}
          aria-disabled={busy}
          data-chosen={mark("discard")}
          onClick={onDiscard}
        >
          {discard}
          {shortcuts[1] && <kbd>{shortcuts[1]}</kbd>}
        </Button>
      </div>
      {props.foot}
    </section>
  );
}
