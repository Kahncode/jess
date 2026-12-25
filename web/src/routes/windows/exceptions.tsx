// A window on one date (features §7): other hours than its weekday's, or nothing that day.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { Line, Lines, Warning } from "@/components/surfaces";
import { rangeOf, withDate } from "./week";
import { useFormat } from "@/shell/format";
import type { Window } from "./data";
import { TimeFields } from "./fields";
import { BACKWARDS, typedRange } from "./typed";
import { useRangeText } from "./words";

const KINDS = [
  { id: "nothing", label: "Nothing that day" },
  { id: "hours", label: "Other hours" },
];

function AddException({ window, onChange }: { window: Window; onChange: (next: Window) => void }) {
  const [on, setOn] = useState("");
  const [kind, setKind] = useState("nothing");
  const [times, setTimes] = useState({ from: "09:00", to: "12:00" });
  const [wrong, setWrong] = useState("");
  const add = () => {
    const range = kind === "hours" ? typedRange(times) : null;
    if (!on) setWrong("Choose a date first.");
    else if (kind === "hours" && !range) setWrong(BACKWARDS);
    else {
      setWrong("");
      setOn("");
      onChange(withDate(window, on, range));
    }
  };
  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <Field
          label="Date"
          type="date"
          value={on}
          onChange={(event) => {
            setOn(event.target.value);
          }}
        />
        <Segmented label="That day" segments={KINDS} value={kind} onChange={setKind} />
      </div>
      {kind === "hours" && <TimeFields times={times} onChange={setTimes} />}
      {wrong && <Warning>{wrong}</Warning>}
      <div>
        <Button action="add" small onClick={add}>
          Add an exception
        </Button>
      </div>
    </>
  );
}

/** Those to come, each with a way to remove it, then one to add. */
export function Exceptions(props: { window: Window; onChange: (next: Window) => void }) {
  const { window, onChange } = props;
  const format = useFormat();
  const text = useRangeText();
  const today = format.dayKey(new Date());
  const coming = window.hours.dates.filter((each) => each.on >= today);
  return (
    <div className="sec" role="group" aria-label="On a date">
      <span className="label">On a date</span>
      {coming.length > 0 && (
        <Lines>
          {coming.map(({ on, ranges }) => {
            const day = format.day(`${on}T12:00:00`);
            return (
              <Line
                key={on}
                main={day}
                note={ranges.map((each) => text(rangeOf(each))).join(", ") || "Nothing that day"}
                end={
                  <Button
                    action="delete"
                    small
                    square
                    aria-label={`Remove the exception, ${day}`}
                    onClick={() => {
                      onChange(withDate(window, on, undefined));
                    }}
                  />
                }
              />
            );
          })}
        </Lines>
      )}
      <AddException window={window} onChange={onChange} />
    </div>
  );
}
