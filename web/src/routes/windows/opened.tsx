// The window open under the week: its name, its times that day and the days it has them, whether it is for work, its
// exceptions, and removing it. Everything a drag does can be typed here.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Card, Warning } from "@/components/surfaces";
import { type Range, timeText } from "@/lib/hours";
import { useFormat } from "@/shell/format";
import type { Window } from "./data";
import { Exceptions } from "./exceptions";
import { DayPicks, TimeFields, WorkSwitch } from "./fields";
import { BACKWARDS, typedRange } from "./typed";
import { daysWith, rangesOn, type Spot, toggled, withoutSpot, withSpot } from "./week";

interface OpenedProps {
  window: Window;
  spot: Spot;
  range: Range;
  onChange: (next: Window) => void;
  onRemove: (id: string) => void;
  onClose: () => void;
}

function Name({ window, onChange }: Pick<OpenedProps, "window" | "onChange">) {
  const [name, setName] = useState(window.name);
  const [saved, setSaved] = useState(window.name);
  // Renamed or undone: shown again as it is, the field staying in place with its focus
  if (saved !== window.name) {
    setSaved(window.name);
    setName(window.name);
  }
  const save = () => {
    const typed = name.trim();
    if (!typed) setName(window.name);
    else if (typed !== window.name) onChange({ ...window, name: typed });
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    save();
  };
  return (
    <form onSubmit={submit}>
      <Field
        label="Name"
        value={name}
        maxLength={60}
        onBlur={save}
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
    </form>
  );
}

function When({ window, spot, range, onChange }: OpenedProps) {
  const typed = { from: timeText(range.from), to: timeText(range.to) };
  const [times, setTimes] = useState(typed);
  const [wrong, setWrong] = useState("");
  const [saved, setSaved] = useState(typed);
  // Typed, dragged or undone: shown again as they are, the fields staying in place with their focus
  if (saved.from !== typed.from || saved.to !== typed.to) {
    setSaved(typed);
    setTimes(typed);
    setWrong("");
  }
  const save = () => {
    const next = typedRange(times);
    const others = rangesOn(window, spot.day).filter((_, at) => at !== spot.nth);
    if (!next) setWrong(BACKWARDS);
    else if (others.some((each) => each.from < next.to && next.from < each.to))
      setWrong("This window has another time then.");
    else {
      setWrong("");
      if (next.from !== range.from || next.to !== range.to) onChange(withSpot(window, spot, next));
    }
  };
  return (
    <>
      <TimeFields times={times} onChange={setTimes} onLeave={save} />
      {wrong && <Warning>{wrong}</Warning>}
    </>
  );
}

function Actions({
  window,
  spot,
  day,
  onChange,
  onRemove,
  onClose,
}: OpenedProps & { day: string }) {
  const isLast = window.hours.weekly.length === 1;
  return (
    <div className="flex flex-wrap gap-2">
      <Button action="confirm" onClick={onClose}>
        Done
      </Button>
      {!isLast && (
        <Button
          action="skip"
          onClick={() => {
            onChange(withoutSpot(window, spot));
            onClose();
          }}
        >
          Not on {day}
        </Button>
      )}
      <Button
        action="delete"
        variant="delete"
        onClick={() => {
          onRemove(window.id);
          onClose();
        }}
      >
        Remove the window
      </Button>
    </div>
  );
}

export function OpenedWindow(props: OpenedProps) {
  const { window, spot, range, onChange } = props;
  const day = useFormat().weekdayName(spot.day, "long");
  return (
    <Card label={`${window.name}, ${day}`}>
      <h3>
        {window.name}, {day}
      </h3>
      <Name window={window} onChange={onChange} />
      <When {...props} />
      <DayPicks
        label="At these times on"
        chosen={daysWith(window, range)}
        onToggle={(other) => {
          const next = toggled(window, other, range);
          // Its only day: removing it is Remove's
          if (next.hours.weekly.length) onChange(next);
        }}
      />
      <WorkSwitch
        on={window.work}
        onChange={(work) => {
          onChange({ ...window, work });
        }}
      />
      <Exceptions window={window} onChange={onChange} />
      <Actions {...props} day={day} />
    </Card>
  );
}
