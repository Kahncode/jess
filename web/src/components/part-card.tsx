// A part of what you bring from elsewhere (daily-1-parts.js): what each thing becomes, grouped, with Skip on each; what is
// left out, closed, with Keep on each; then one Keep that counts, and Skip for all of it. It knows nothing of the kinds:
// tasks, notes, rules, a routine with its scripts, or several of them, are all things with a name and a line. A long part
// shows a few and opens the rest; only the rows in view are drawn (`.part` in added.css).

import { Fragment, type Ref, useEffect, useId, useRef, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { Found, type FoundGroup, type FoundThing } from "@/components/found";

export interface LeftOut extends FoundThing {
  /** Jess made nothing of it, so there is nothing to take back. */
  nothing?: boolean | undefined;
}

export interface PartCardProps {
  title: string;
  why: string;
  /** What it would become, grouped. */
  groups: FoundGroup[];
  /** What Jess leaves out, each with why. */
  leftOut: LeftOut[];
  /** The ids of those that Keep leaves out: skipped by you, or left out and not taken back. */
  out: ReadonlySet<string>;
  /** Its button, with the count: "Add 41". */
  keep: string;
  onToggle: (id: string, out: boolean) => void;
  onKeep: () => void;
  onSkip: () => void;
  busy?: boolean | undefined;
  /** The keys of Keep and of Skip. */
  shortcuts?: (string | undefined)[] | undefined;
  /** The answer given, while it is marked (use-answer.ts). */
  chosen?: "keep" | "skip" | null | undefined;
  card?: Ref<HTMLElement> | undefined;
}

// How many a long part shows before it is opened. One a little longer is shown whole
const FEW = 6;
const LONG = 10;

/** The first `most` things, in their groups. */
function firstOf(groups: FoundGroup[], most: number): FoundGroup[] {
  let left = most;
  return groups.flatMap((group) => {
    const things = group.things.slice(0, left);
    left -= things.length;
    return things.length ? [{ ...group, things }] : [];
  });
}

/** The things, a few at first; opening the rest puts the keyboard on the first of them. */
function Things({ groups, out, onToggle }: Pick<PartCardProps, "groups" | "out" | "onToggle">) {
  const [all, setAll] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const count = groups.reduce((sum, { things }) => sum + things.length, 0);
  const long = count > LONG;
  useEffect(() => {
    if (!all) return;
    [...(list.current?.querySelectorAll<HTMLElement>("[role=listitem] button") ?? [])]
      .at(FEW)
      ?.focus();
  }, [all]);
  return (
    <div ref={list}>
      {(long && !all ? firstOf(groups, FEW) : groups).map(({ id, label, things }) => (
        <Fragment key={id}>
          {label && <p className="label">{label}</p>}
          <div role="list" aria-label={label ?? "What it becomes"}>
            {things.map((thing) => (
              <Found
                key={thing.id}
                thing={thing}
                skipped={out.has(thing.id)}
                onToggle={() => {
                  onToggle(thing.id, !out.has(thing.id));
                }}
              />
            ))}
          </div>
        </Fragment>
      ))}
      {long && !all && (
        <p className="more">
          <LinkButton
            onClick={() => {
              setAll(true);
            }}
          >
            Show the {count - FEW} others
          </LinkButton>
        </p>
      )}
    </div>
  );
}

export function PartCard(props: PartCardProps) {
  const { title, why, groups, leftOut, out, keep, onToggle, onKeep, onSkip } = props;
  const { busy, shortcuts = [], chosen, card } = props;
  const heading = useId();
  const some = [...groups.flatMap(({ things }) => things), ...leftOut].some(
    ({ id }) => !out.has(id),
  );
  const stillOut = leftOut.filter(({ id }) => out.has(id)).length;
  const mark = (answer: "keep" | "skip") => (chosen === answer ? "" : undefined);
  return (
    <section ref={card} className="card found part" aria-labelledby={heading}>
      <div>
        <h3 id={heading}>{title}</h3>
        <p className="muted">{why}</p>
      </div>
      {groups.length > 0 && <Things groups={groups} out={out} onToggle={onToggle} />}
      {leftOut.length > 0 && (
        <details className="nothing">
          <summary>{stillOut} left out</summary>
          <div role="list" aria-label="Left out">
            {leftOut.map((thing) => (
              <Found
                key={thing.id}
                thing={thing}
                skipped={false}
                left={out.has(thing.id)}
                onToggle={
                  thing.nothing
                    ? undefined
                    : () => {
                        onToggle(thing.id, !out.has(thing.id));
                      }
                }
              />
            ))}
          </div>
        </details>
      )}
      <div className="flex flex-wrap gap-2" data-answering={chosen ? "" : undefined}>
        <Button
          action="confirm"
          variant="primary"
          disabled={!some}
          aria-disabled={busy}
          data-chosen={mark("keep")}
          onClick={onKeep}
        >
          <span className="num">{keep}</span>
          {shortcuts[0] && <kbd>{shortcuts[0]}</kbd>}
        </Button>
        <Button action="skip" aria-disabled={busy} data-chosen={mark("skip")} onClick={onSkip}>
          Skip this part
          {shortcuts[1] && <kbd>{shortcuts[1]}</kbd>}
        </Button>
      </div>
      <p className="small muted">Nothing is added until you say so.</p>
    </section>
  );
}
