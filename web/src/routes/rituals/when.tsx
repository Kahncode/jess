// When a ritual runs (jess-automations.js, "A ritual"): following your hours, or at a time you set on days you choose.

import { type SubmitEvent, useId, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { Card, Warning } from "@/components/surfaces";
import { DayPicks } from "@/routes/windows/fields";
import { pressed, useDays } from "@/routes/windows/typed";
import { useFormat } from "@/shell/format";
import type { Ritual, Schedule } from "./data";
import {
  choices,
  EVERY_DAY,
  FOLLOWS,
  type Follows,
  followsWords,
  scheduleOf,
  type TypedTime,
  typedOf,
} from "./schedule";
import { refusal, type RitualWrites } from "./writes";

/** Every which day, and at what time. */
export function TimeFields({
  typed,
  onType,
}: {
  typed: TypedTime;
  onType: (typed: TypedTime) => void;
}) {
  const id = useId();
  const several = typed.every === "days" || typed.every === "first";
  return (
    <>
      <div className="flex flex-wrap gap-3">
        <div className="min-w-0 grid gap-1">
          <label className="label" htmlFor={id}>
            Every
          </label>
          <select
            id={id}
            className="field"
            value={typed.every}
            onChange={(event) => {
              onType({ ...typed, every: event.target.value });
            }}
          >
            {choices(useDays()).map((choice) => (
              <option key={choice.id} value={choice.id}>
                {choice.label}
              </option>
            ))}
          </select>
        </div>
        <Field
          label="At"
          type="time"
          required
          value={typed.at}
          onChange={(event) => {
            onType({ ...typed, at: event.target.value });
          }}
        />
      </div>
      {several && (
        <DayPicks
          label="Days"
          chosen={typed.days}
          onToggle={(day) => {
            onType({ ...typed, days: pressed(typed.days, day) });
          }}
        />
      )}
    </>
  );
}

/** What it follows, to choose for one that has a time of its own until now. */
function PickFollows({ onPick }: { onPick: (follows: Follows) => void }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="What it follows">
      {(Object.keys(FOLLOWS) as Follows[]).map((follows) => (
        <button
          key={follows}
          type="button"
          className="pick"
          onClick={() => {
            onPick(follows);
          }}
        >
          {FOLLOWS[follows].pick}
        </button>
      ))}
    </div>
  );
}

/** The time it has, or one to start from: its next one, every day. */
function startsFrom(ritual: Ritual): TypedTime {
  if (ritual.schedule.kind === "at_time") return typedOf(ritual.schedule);
  const at = ritual.usual_at ? new Date(ritual.usual_at) : null;
  const two = (n: number) => String(n).padStart(2, "0");
  const time = at ? `${two(at.getHours())}:${two(at.getMinutes())}` : "09:00";
  if (at && ritual.schedule.follows === "work_week_end")
    return { every: `day:${String((at.getDay() + 6) % 7)}`, days: [], at: time };
  return { every: "all", days: EVERY_DAY, at: time };
}

const HOURS = "hours";
const TIME = "time";

/** `title`: of the card. `onSaved`: once a change went through. */
export function WhenCard({
  ritual,
  writes,
  title = "When",
  onSaved,
}: {
  ritual: Ritual;
  writes: RitualWrites;
  title?: string;
  onSaved?: () => void;
}) {
  const format = useFormat();
  const { kind } = ritual.schedule;
  const held = kind === "follows_hours" ? HOURS : TIME;
  const [way, setWay] = useState<string | null>(null);
  const [typed, setTyped] = useState<TypedTime | null>(null);
  const [refused, setRefused] = useState("");
  const shown = way ?? held;
  const time = typed ?? startsFrom(ritual);
  const save = async (schedule: Schedule) => {
    setRefused("");
    try {
      await writes.change(ritual.id, (now) => ({ ...now, schedule }));
      setWay(null);
      setTyped(null);
      onSaved?.();
    } catch (error) {
      setRefused(refusal(error));
    }
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const schedule = scheduleOf(time);
    if (schedule) void save(schedule);
    else setRefused("Choose at least one day, and a time.");
  };
  return (
    <Card label={title}>
      <h3>{title}</h3>
      <div>
        <Segmented
          label="When it runs"
          segments={[
            { id: HOURS, label: "Follows my hours" },
            { id: TIME, label: "At a time I set" },
          ]}
          value={shown}
          onChange={(id) => {
            setRefused("");
            setWay(id);
          }}
        />
      </div>
      {shown === HOURS && held === HOURS && <p className="muted">{followsWords(format, ritual)}</p>}
      {shown === HOURS && held === TIME && (
        <PickFollows onPick={(follows) => void save({ kind: "follows_hours", follows })} />
      )}
      {shown === TIME && (
        <form className="grid gap-3" onSubmit={submit}>
          <TimeFields typed={time} onType={setTyped} />
          {(typed !== null || held === HOURS) && (
            <div>
              <Button type="submit" action="confirm">
                Save the time
              </Button>
            </div>
          )}
        </form>
      )}
      {refused && <Warning>{refused}</Warning>}
    </Card>
  );
}
