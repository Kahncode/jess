// What Jess made of something you added (daily-5-capture.js, After a note and Shared from Android): what is added, each
// with Change and all with Undo all; and what it found in outside material, each with Skip and all with one Keep.

import { type ReactNode, useState } from "react";

import type { Action } from "@/components/actions";
import { Button } from "@/components/button";
import { rubOut, strikeOut } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

/** Another way to have read it: "Add it as another one". */
export interface OtherReading {
  label: string;
  action: Action;
  onPress: () => void;
}

export interface Captured {
  id: string;
  name: string;
  /** What it became: "Task · 10 min", "Added to Home repairs". */
  became: string;
  /** What Change offers under it, when it isn't one thing to open. */
  others?: OtherReading[] | undefined;
}

function Thing({
  thing: { id, name, became, others },
  onChange,
}: {
  thing: Captured;
  onChange: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="captured" role="listitem">
      <span className="text">
        <span>{name}</span>
        <span className="small muted">{became}</span>
      </span>
      <Button
        action="edit"
        small
        aria-label={`Change ${name}`}
        aria-expanded={others ? open : undefined}
        onClick={() => {
          if (others) setOpen(!open);
          else onChange(id);
        }}
      >
        Change
      </Button>
      {open && others && (
        <div className="others">
          {others.map(({ label, action, onPress }) => (
            <Button key={label} action={action} small onClick={onPress}>
              {label}
            </Button>
          ))}
        </div>
      )}
    </div>
  );
}

export interface CapturedListProps {
  title: string;
  things: Captured[];
  onChange: (id: string) => void;
  /** Take all of it back; left out when there is nothing to. */
  onUndoAll?: (() => void) | undefined;
  /** Its answer is on its way. */
  busy?: boolean | undefined;
  /** Why it couldn't be. */
  children?: ReactNode;
}

/** What is added, or was there already. */
export function CapturedList(props: CapturedListProps) {
  const { title, things, onChange, onUndoAll, busy, children } = props;
  return (
    <section className="sec" aria-label={title}>
      <div className="flex items-center gap-2">
        <h2 className="grow">{title}</h2>
        {onUndoAll && (
          <Button action="undo" small aria-disabled={busy} onClick={onUndoAll}>
            Undo all
          </Button>
        )}
      </div>
      {children}
      <div role="list" aria-label={title}>
        {things.map((thing) => (
          <Thing key={thing.id} thing={thing} onChange={onChange} />
        ))}
      </div>
    </section>
  );
}

function Found({
  thing: { name, became },
  skipped,
  onToggle,
}: {
  thing: Captured;
  skipped: boolean;
  onToggle: () => void;
}) {
  const { ref } = useDrawn<HTMLDivElement, boolean>(skipped, (marks, row, was) => {
    if (skipped) strikeOut(marks, row);
    else if (was) rubOut(marks, row);
  });
  return (
    <div ref={ref} className="captured" role="listitem" data-skipped={skipped ? "" : undefined}>
      <span className="text">
        <span>
          <span className="name">{name}</span>
        </span>
        <span className="small muted">{became}</span>
      </span>
      <Button
        action={skipped ? "confirm" : "skip"}
        small
        aria-label={`${skipped ? "Keep" : "Skip"} ${name}`}
        onClick={onToggle}
      >
        {skipped ? "Keep" : "Skip"}
      </Button>
    </div>
  );
}

export interface FoundCardProps {
  things: Captured[];
  /** Those to add, and those left out. */
  onKeep: (kept: string[], skipped: string[]) => void;
  onDiscard: () => void;
  busy?: boolean | undefined;
}

/** What was found in outside material: nothing of it is added before Keep. */
export function FoundCard({ things, onKeep, onDiscard, busy }: FoundCardProps) {
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(new Set());
  const kept = things.filter(({ id }) => !skipped.has(id)).map(({ id }) => id);
  const toggle = (id: string) => {
    const next = new Set(skipped);
    if (!next.delete(id)) next.add(id);
    setSkipped(next);
  };
  return (
    <section className="card" aria-label="What I found">
      <div role="list" aria-label="What I found">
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
      <div className="flex flex-wrap gap-2">
        <Button
          action="confirm"
          variant="primary"
          disabled={!kept.length}
          aria-disabled={busy}
          onClick={() => {
            onKeep(
              kept,
              things.filter(({ id }) => skipped.has(id)).map(({ id }) => id),
            );
          }}
        >
          Keep <span className="num">{kept.length}</span>
        </Button>
        <Button action="close" aria-disabled={busy} onClick={onDiscard}>
          Discard
        </Button>
      </div>
    </section>
  );
}
