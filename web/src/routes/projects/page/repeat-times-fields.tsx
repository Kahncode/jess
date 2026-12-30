// The times of day of the Repeat form (plan-item-1-repeat.js): one, several, or every so many hours between two.

import { Button } from "@/components/button";
import { useFormat } from "@/shell/format";
import { clock } from "../repeats";
import { listed } from "../when/words";
import { Field } from "./panels";
import { type HoursTyped, type SetValues, timesOf, type Values } from "./repeat-draft";

/** Its times, beside how often: some time after it was last done has one at most. */
export function AtFields({ values, set }: { values: Values; set: SetValues }) {
  if (!values.at || (values.kind === "schedule" && values.hours)) return null;
  const times = values.kind === "schedule" ? values.at : values.at.slice(0, 1);
  return times.map((time, at) => (
    // Two may be the same while typed, so a time is told apart by its place
    <span key={at} className="flex items-end gap-1">
      <Field
        label={at ? "And at" : "At"}
        type="time"
        short
        required={false}
        value={time}
        onValue={(typed) => {
          set({ at: times.map((each, place) => (place === at ? typed : each)) });
        }}
      />
      {at > 0 && (
        <Button
          small
          aria-label={`Remove ${time || "this time"}`}
          onClick={() => {
            set({ at: times.filter((_, place) => place !== at) });
          }}
        >
          Remove
        </Button>
      )}
    </span>
  ));
}

/** "Hours apart 3, First at 09:00, Last by 18:00", and the times that makes. */
export function HoursFields({
  values,
  hours,
  set,
}: {
  values: Values;
  hours: HoursTyped;
  set: SetValues;
}) {
  const format = useFormat();
  const change = (name: keyof HoursTyped) => (typed: string) => {
    set({ hours: { ...hours, [name]: typed } });
  };
  const times = timesOf(values).map((time) => clock(format, time));
  return (
    <div className="grid gap-2">
      <div className="p-fields flex flex-wrap gap-2">
        <Field
          label="Hours apart"
          type="number"
          short
          min={1}
          max={23}
          value={hours.every}
          onValue={change("every")}
        />
        <Field label="First at" type="time" short value={hours.from} onValue={change("from")} />
        <Field
          label="Last by"
          type="time"
          short
          min={hours.from}
          value={hours.to}
          onValue={change("to")}
        />
      </div>
      {times.length > 0 && <p className="small muted">At {listed(times)}.</p>}
    </div>
  );
}
