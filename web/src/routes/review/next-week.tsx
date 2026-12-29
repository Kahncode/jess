// Next week's objectives, in the weekly review (daily-7-review.js): those you kept, what wasn't done, and what Jess
// suggests, already ticked. Going on keeps the ticked ones.

import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { AddObjective } from "@/routes/week/objectives/adding";
import { useObjectiveWrites } from "@/routes/week/objectives/data";
import { useFormat } from "@/shell/format";
import type { Review } from "./data";
import { PartHead } from "./part-head";
import type { SuggestionTicks } from "./use-ticks";
import { takesWords, timeLeft, whySuggested } from "./words";

interface TickProps {
  title: string;
  note: string;
  right: string;
  on: boolean;
  onToggle: () => void;
}

function Tick({ title, note, right, on, onToggle }: TickProps) {
  return (
    <div className="item p-small" role="listitem">
      <button
        type="button"
        className={on ? "btn sm p-square p-on" : "btn sm p-square"}
        aria-pressed={on}
        aria-label={`Keep ${title}`}
        onClick={onToggle}
      >
        {on && <Icon name="check" />}
      </button>
      <span className="min-w-0 grid grow">
        <span className="name">{title}</span>
        {note && <span className="small muted">{note}</span>}
      </span>
      <span className="small muted num">{right}</span>
    </div>
  );
}

interface Row extends TickProps {
  id: string;
}

function Group({ title, rows }: { title: string; rows: readonly Row[] }) {
  if (!rows.length) return null;
  return (
    <section aria-label={title}>
      <h3 className="label">{title}</h3>
      <div className="items" role="list">
        {rows.map(({ id, ...row }) => (
          <Tick key={id} {...row} />
        ))}
      </div>
    </section>
  );
}

export interface NextWeekProps {
  review: Review;
  name: string;
  /** The week it plans, in a sentence. */
  called: string;
  ticks: SuggestionTicks;
}

export function NextWeek({ review, name, called, ticks }: NextWeekProps) {
  const format = useFormat();
  const navigate = useNavigate();
  const writes = useObjectiveWrites(review.week, called);
  const [failed, setFailed] = useState(false);
  const { objectives, suggestions, kept_min: kept, free_min: free } = review.next_week;
  const suggested = suggestions.map((each) => {
    const { item, left_min: left } = each;
    const row: Row = {
      id: item.id,
      title: item.title,
      note: whySuggested(format, each),
      right: timeLeft(left),
      on: ticks.isOn(item.id),
      onToggle: () => {
        ticks.toggle(item.id);
      },
    };
    return { row, again: each.why === "not_done", left };
  });
  const chosen = objectives.map(({ item, parent }): Row => ({
    id: item.id,
    title: item.title,
    note: parent?.title ?? "",
    right: timeLeft(item.progress?.estimate_total_min ?? item.estimate_min),
    on: true,
    onToggle: () => {
      setFailed(false);
      writes.remove(item).catch(() => {
        setFailed(true);
      });
    },
  }));
  const minutes = suggested.reduce((sum, { row, left }) => sum + (row.on ? (left ?? 0) : 0), kept);
  const any = chosen.length + suggested.length > 0;
  return (
    <>
      <PartHead title={name}>
        {any
          ? `Untick what you don't want. I plan these before the rest. ${takesWords(minutes, free)}`
          : "I have nothing to suggest. Add what counts, and I plan it before the rest."}
      </PartHead>
      <Group title={`For ${called}`} rows={chosen} />
      <Group
        title="Not done this week"
        rows={suggested.filter(({ again }) => again).map(({ row }) => row)}
      />
      <Group
        title="What I suggest"
        rows={suggested.filter(({ again }) => !again).map(({ row }) => row)}
      />
      {failed && <Warning>That didn&apos;t go through. Try again.</Warning>}
      <AddObjective
        week={{
          first: review.week,
          called,
          writes,
          moves: {
            open: (id) => void navigate({ to: "/projects/$itemId", params: { itemId: id } }),
          },
        }}
      />
    </>
  );
}
