// A new window: its name, its days, its times and whether it is for work. It then shows on the week, open.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import type { NewWindow } from "./data";
import { DayPicks, TimeFields, WorkSwitch } from "./fields";
import { BACKWARDS, pressed, typedRange } from "./typed";
import { hoursOf } from "./week";

const WEEKDAYS = [0, 1, 2, 3, 4];

export function AddWindow({
  onAdd,
  onClose,
}: {
  onAdd: (window: NewWindow) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [days, setDays] = useState(WEEKDAYS);
  const [times, setTimes] = useState({ from: "09:00", to: "12:00" });
  const [work, setWork] = useState(false);
  const [wrong, setWrong] = useState("");
  const add = (event: SubmitEvent) => {
    event.preventDefault();
    const range = typedRange(times);
    if (!name.trim()) setWrong("Give it a name first.");
    else if (!days.length) setWrong("Choose a day first.");
    else if (!range) setWrong(BACKWARDS);
    else {
      setWrong("");
      const weekly = days.map((day) => ({ day, ...hoursOf(range) }));
      const hours = { weekly, dates: [] };
      onAdd({ name: name.trim(), hours, zone_mode: "follows_me", work });
    }
  };
  return (
    <form className="card" aria-label="A new window" onSubmit={add}>
      <h3>A new window</h3>
      <Field
        label="Name"
        value={name}
        maxLength={60}
        autoFocus
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
      <DayPicks
        label="On"
        chosen={days}
        onToggle={(day) => {
          setDays(pressed(days, day));
        }}
      />
      <TimeFields times={times} onChange={setTimes} />
      <WorkSwitch on={work} onChange={setWork} />
      {wrong && <Warning>{wrong}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="add">
          Add it
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
