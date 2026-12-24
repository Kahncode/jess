// What the forms of windows and rules share: days to press, and two times of a day.

import { Field } from "@/components/field";
import { type Times, useDays } from "./typed";

export function DayPicks({
  label,
  chosen,
  onToggle,
}: {
  label: string;
  chosen: readonly number[];
  onToggle: (day: number) => void;
}) {
  return (
    <div className="grid gap-1">
      <span className="label">{label}</span>
      <div className="day-pick" role="group" aria-label={label}>
        {useDays().map(({ day, name, label: full }) => (
          <button
            key={day}
            type="button"
            className={chosen.includes(day) ? "btn sm p-on" : "btn sm"}
            aria-label={full}
            aria-pressed={chosen.includes(day)}
            onClick={() => {
              onToggle(day);
            }}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}

export function TimeFields({
  times,
  onChange,
  onLeave,
}: {
  times: Times;
  onChange: (times: Times) => void;
  /** A field is left, or Enter pressed in it. */
  onLeave?: (() => void) | undefined;
}) {
  const field = (name: keyof Times, label: string) => (
    <Field
      label={label}
      type="time"
      required
      value={times[name]}
      onChange={(event) => {
        onChange({ ...times, [name]: event.target.value });
      }}
      onBlur={onLeave}
      onKeyDown={(event) => {
        if (event.key !== "Enter" || !onLeave) return;
        event.preventDefault();
        onLeave();
      }}
    />
  );
  return (
    <div className="flex flex-wrap gap-3">
      {field("from", "From")}
      {field("to", "To")}
    </div>
  );
}
