// Changing how a goal is measured, among its facts. Another number starts without readings, which the form says first.

import { type SubmitEvent, useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { useFocusInside } from "@/shell/focus";
import type { Goal } from "./data";
import { draftOf, EMPTY, type MeasureDraft, measureOf, problemOf } from "./measure-draft";
import { MeasureFields } from "./measure-fields";
import { useGoalWrites } from "./writes";

const FAILED = "I couldn't save this. Try again.";
const REFUSED: Record<string, string> = {
  not_a_read: "That app can't be read any more. Choose another way.",
  not_found: "That app isn't connected any more. Choose another way.",
};

/** Its readings are of another number once this is saved. */
function losesReadings({ measure, readings }: Goal, draft: MeasureDraft): boolean {
  if (!measure || !readings.length) return false;
  const was = draftOf(measure, 0);
  return (["how", "name", "unit", "page"] as const).some((key) => was[key] !== draft[key].trim());
}

export function MeasureForm({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const writes = useGoalWrites();
  const form = useFocusInside();
  const [draft, setDraft] = useState(() =>
    goal.measure ? draftOf(goal.measure, goal.target) : EMPTY,
  );
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    const measure = measureOf(draft);
    if (measure) await writes.setMeasure(goal.id, measure);
    else if (goal.measure) await writes.removeMeasure(goal.id);
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const problem = problemOf(draft);
    setFailed(problem);
    if (problem) return;
    setBusy(true);
    save().then(onClose, (error: unknown) => {
      setFailed((error instanceof ApiError ? REFUSED[error.code ?? ""] : undefined) ?? FAILED);
      setBusy(false);
    });
  };
  return (
    <form
      ref={form}
      className="grid gap-3"
      aria-label="How it is measured"
      onSubmit={submit}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <MeasureFields draft={draft} onDraft={setDraft} />
      {losesReadings(goal, draft) && (
        <p className="small muted">This is another number, so its readings start again.</p>
      )}
      {failed && <Warning>{failed}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm" disabled={busy}>
          Save
        </Button>
        <Button action="close" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
