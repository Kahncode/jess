// A new week (plan-week-1-objectives.js, features §7): what wasn't done comes first, already ticked, with how many weeks
// it has been chosen. Nothing is copied until you keep it; what you untick isn't suggested again.

import { useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { ordinal } from "@/routes/projects/words";
import type { Suggestion } from "./data";
import type { Objectives } from "./use-objectives";
import { suggestionNote } from "./words";

function Suggested({
  suggestion,
  on,
  onToggle,
}: {
  suggestion: Suggestion;
  on: boolean;
  onToggle: () => void;
}) {
  const format = useFormat();
  const { item, weeks_chosen } = suggestion;
  const note = suggestionNote(format, suggestion);
  return (
    <div className="item p-small" role="listitem">
      <button
        type="button"
        className={on ? "btn sm p-square p-on" : "btn sm p-square"}
        aria-pressed={on}
        aria-label={`Keep ${item.title}`}
        onClick={onToggle}
      >
        {on && <Icon name="check" />}
      </button>
      <span className="grid grow">
        <span className="name">{item.title}</span>
        {note && <span className="small muted">{note}</span>}
      </span>
      {/* This week counts, once it is kept */}
      <span className="small muted num">{ordinal(weeks_chosen + 1)} week</span>
    </div>
  );
}

/** `onSettled`: the card goes, so the focus has to go elsewhere. */
export function Carried({ week, onSettled }: { week: Objectives; onSettled: () => void }) {
  const [left, setLeft] = useState<ReadonlySet<string>>(new Set());
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState(false);
  const ids = week.suggestions.map((suggestion) => suggestion.item.id);
  const kept = ids.filter((id) => !left.has(id));
  const toggle = (id: string) => {
    const next = new Set(left);
    if (!next.delete(id)) next.add(id);
    setLeft(next);
  };
  const settle = () => {
    setSending(true);
    setFailed(false);
    week.writes
      .settle(
        kept,
        ids.filter((id) => left.has(id)),
      )
      .then(onSettled, () => {
        setFailed(true);
      })
      .finally(() => {
        setSending(false);
      });
  };
  return (
    <section className="card" aria-label="Not done last week">
      <div>
        <h2>Not done last week</h2>
        <p className="muted">Still want these this week? I plan them first.</p>
      </div>
      <div className="items" role="list" aria-label="Not done last week">
        {week.suggestions.map((suggestion) => (
          <Suggested
            key={suggestion.item.id}
            suggestion={suggestion}
            on={!left.has(suggestion.item.id)}
            onToggle={() => {
              toggle(suggestion.item.id);
            }}
          />
        ))}
      </div>
      {failed && <Warning>That didn&apos;t go through. Try again.</Warning>}
      <div className="flex">
        <Button variant="primary" action="confirm" disabled={sending} onClick={settle}>
          {kept.length ? "Keep the ticked ones" : "Keep none of them"}
        </Button>
      </div>
    </section>
  );
}
