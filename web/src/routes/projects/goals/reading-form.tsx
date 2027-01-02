// A reading given by hand: where the number is, today or on a day before.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { useFocusInside } from "@/shell/focus";
import { useFormat } from "@/shell/format";
import type { Goal, Measure } from "./data";
import { TextField } from "./measure-fields";
import { measureText } from "./words";
import { useGoalWrites } from "./writes";

const NOON = 12 * 60;

export function ReadingForm({
  goal,
  measure,
  onClose,
}: {
  goal: Goal;
  measure: Measure;
  onClose: () => void;
}) {
  const format = useFormat();
  const writes = useGoalWrites();
  const form = useFocusInside();
  const today = format.dayKey(new Date());
  const [value, setValue] = useState("");
  const [day, setDay] = useState(today);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const save = (event: SubmitEvent) => {
    event.preventDefault();
    if (!value.trim()) return;
    setFailed(false);
    setBusy(true);
    const at = day && day < today ? format.moment(day, NOON).toISOString() : null;
    writes.addReading(goal.id, Number(value), at).then(onClose, () => {
      setFailed(true);
      setBusy(false);
    });
  };
  return (
    <form
      ref={form}
      className="grid gap-3"
      aria-label="Add a reading"
      onSubmit={save}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <div className="p-fields p-measure">
        <TextField
          label={measureText(measure)}
          type="number"
          step="any"
          inputMode="decimal"
          required
          value={value}
          onText={setValue}
        />
        <TextField label="When" type="date" required max={today} value={day} onText={setDay} />
      </div>
      {failed && <Warning>I couldn&apos;t save this. Try again.</Warning>}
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
