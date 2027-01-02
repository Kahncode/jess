// The last change Jess made to a skill or a script by itself (jess-brain-2-skills.js, "A script I changed"): in use, so
// its page says why, what it was and what it is, with Undo.

import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { spokenDay } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";
import { useUndo } from "@/shell/undo-context";
import type { LastChange, OwnChange } from "./data";
import type { OneWrite } from "./use-sending";

/** Its words, as text: a change you said yes to may have been shaped by someone else's. */
export function BeforeAndNow({ change: { different, before, after } }: { change: OwnChange }) {
  return (
    <Lines>
      {different && (
        <Line
          main="What is different"
          note={<span className="whitespace-pre-line">{different}</span>}
        />
      )}
      <Line main="Before" note={<span className="whitespace-pre-line">{before}</span>} />
      <Line main="Now" note={<span className="whitespace-pre-line">{after}</span>} />
    </Lines>
  );
}

export function Changed({ change, sending }: { change: LastChange | null; sending: OneWrite }) {
  const format = useFormat();
  const undo = useUndo();
  if (!change) return null;
  const { change_set_id: id, can_undo: canUndo, with_others: withOthers } = change;
  const heading = `I changed this ${spokenDay(format, change.at, (at) => `on ${format.date(at)}`)}`;
  return (
    <section className="card" aria-label={heading}>
      <div>
        <h3>{heading}</h3>
        <p className="muted">{change.why}</p>
      </div>
      <BeforeAndNow change={change} />
      {!canUndo && (
        <p className="small muted">
          It changed again since, so Undo can&apos;t bring it back. History can.
        </p>
      )}
      {canUndo && withOthers && (
        <p className="small muted">Undo takes back everything I changed with it.</p>
      )}
      {canUndo && (
        <div>
          <Button
            action="undo"
            disabled={sending.busy}
            onClick={() => void sending.run(() => undo(id))}
          >
            Undo
          </Button>
        </div>
      )}
    </section>
  );
}
