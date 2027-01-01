// One Activity entry, open in the pane (jess-activity.js): what happened and when, Undo or why not, and what it
// touched, with "Why I could" beside it. Its cost and "How I did it" come with runs (M6).

import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { changedSince, type Entry, touched } from "@/routes/activity/data";
import { WhyNotified } from "@/routes/activity/why-notified";
import { OpenChanged, OwnChanges } from "@/routes/activity/own-changes";
import { Why } from "@/routes/activity/why";
import { useFormat } from "@/shell/format";
import { useUndo } from "@/shell/undo-context";

function UndoOrWhy({ entry }: { entry: Entry }) {
  const undo = useUndo();
  if (entry.undo === "available")
    return (
      <Button action="undo" onClick={() => void undo(entry.id)}>
        Undo
      </Button>
    );
  if (entry.undo === "changed_since")
    return (
      <div className="say">
        <b>Changed since</b>
        <p>{changedSince(entry)}</p>
      </div>
    );
  if (entry.undo === "undone") return <p className="muted">This was undone.</p>;
  return null;
}

export function EntryPane({ entry, now }: { entry: Entry; now: Date }) {
  const format = useFormat();
  const lines = touched(entry);
  return (
    <section aria-label={entry.summary}>
      <div>
        <h2>{entry.summary}</h2>
        <p className="muted num">
          {entry.agent && `${entry.agent}, `}
          {format.when(entry.created_at, now)}
        </p>
      </div>
      <div className="row">
        <UndoOrWhy entry={entry} />
        <OpenChanged changes={entry.own_changes} />
      </div>
      <div className={entry.why ? "aside" : "contents"}>
        <div className="page">
          {entry.failure && <p className="read">{entry.failure}</p>}
          <WhyNotified notified={entry.notified} />
          <OwnChanges changes={entry.own_changes} />
          {lines.length > 0 && (
            <Lines>
              {lines.map((line) => (
                <Line key={line.key} main={line.name} note={line.note} />
              ))}
            </Lines>
          )}
        </div>
        {entry.why && <Why why={entry.why} now={now} />}
      </div>
    </section>
  );
}
