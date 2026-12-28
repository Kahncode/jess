// What Jess made of something you added (daily-5-capture.js, After a note): what is added, each
// with Change and all with Undo all. What it found in outside material is found.tsx.

import { type ReactNode, useState } from "react";

import type { Action } from "@/components/actions";
import { Button } from "@/components/button";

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
