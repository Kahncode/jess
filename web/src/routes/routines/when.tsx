// When a routine runs (jess-automations.js, "A routine"): following your hours, or at a time you set on days you choose.

import { type SubmitEvent, useId, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { Card, Warning } from "@/components/surfaces";
import { DayPicks } from "@/routes/windows/fields";
import { pressed, useDays } from "@/routes/windows/typed";
import { useFormat } from "@/shell/format";
import type { MadeRoutine, Schedule } from "./data";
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
import { refusal, type RoutineWrites } from "./writes";

interface TimeProps {
  typed: TypedTime;
  onType: (typed: TypedTime) => void;
}

function Every({ typed, onType }: TimeProps) {
  const id = useId();
  return (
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
  );
}

/** Every which day, and at what time. */
export function TimeFields({ typed, onType }: TimeProps) {
  const several = typed.every === "days" || typed.every === "first";
  return (
    <>
      <div className="flex flex-wrap gap-3">
        <Every typed={typed} onType={onType} />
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
function startsFrom(routine: MadeRoutine): TypedTime {
  if (routine.schedule.kind === "at_time") return typedOf(routine.schedule);
  const at = routine.usual_at ? new Date(routine.usual_at) : null;
  const two = (n: number) => String(n).padStart(2, "0");
  const time = at ? `${two(at.getHours())}:${two(at.getMinutes())}` : "09:00";
  if (
    at &&
    routine.schedule.kind === "follows_hours" &&
    routine.schedule.follows === "work_week_end"
  )
    return { every: `day:${String((at.getDay() + 6) % 7)}`, days: [], at: time };
  return { every: "all", days: EVERY_DAY, at: time };
}

const HOURS = "hours";
const TIME = "time";
const EVENT = "event";
const WAYS = { follows_hours: HOURS, at_time: TIME, when_happens: EVENT };

interface WhenProps {
  routine: MadeRoutine;
  writes: RoutineWrites;
  /** Of the card. */
  title?: string;
  /** Once a change went through. */
  onSaved?: (() => void) | undefined;
}

/** The way and the time chosen but not saved yet, and saving them. */
function useSchedule({ routine, writes, onSaved }: WhenProps) {
  const held = WAYS[routine.schedule.kind];
  const [way, setWay] = useState<string | null>(null);
  const [typed, setTyped] = useState<TypedTime | null>(null);
  const [refused, setRefused] = useState("");
  const time = typed ?? startsFrom(routine);
  const save = async (schedule: Schedule) => {
    setRefused("");
    try {
      await writes.change(routine.id, (now) => ({ ...now, schedule }));
      setWay(null);
      setTyped(null);
      onSaved?.();
    } catch (error) {
      setRefused(refusal(error));
    }
  };
  return {
    held,
    shown: way ?? held,
    time,
    toSave: typed !== null || held !== TIME,
    refused,
    setTyped,
    save,
    pickWay: (id: string) => {
      setRefused("");
      setWay(id);
    },
    submit: (event: SubmitEvent) => {
      event.preventDefault();
      const schedule = scheduleOf(time);
      if (schedule) void save(schedule);
      else setRefused("Choose at least one day, and a time.");
    },
  };
}

export function WhenCard(props: WhenProps) {
  const { routine, title = "When" } = props;
  const format = useFormat();
  const { held, shown, time, toSave, refused, setTyped, save, pickWay, submit } =
    useSchedule(props);
  return (
    <Card label={title}>
      <h3>{title}</h3>
      <div>
        <Segmented
          label="When it runs"
          segments={[
            { id: HOURS, label: "Follows my hours" },
            { id: TIME, label: "At a time I set" },
            // Asked for in a chat, which is where it changes too
            ...(held === EVENT ? [{ id: EVENT, label: "When something happens" }] : []),
          ]}
          value={shown}
          onChange={pickWay}
        />
      </div>
      {shown === HOURS && held === HOURS && (
        <p className="muted">{followsWords(format, routine)}</p>
      )}
      {shown === EVENT && (
        <p className="muted">
          Several at once make one run. Ask me in a chat to change what starts it.
        </p>
      )}
      {shown === HOURS && held !== HOURS && (
        <PickFollows onPick={(follows) => void save({ kind: "follows_hours", follows })} />
      )}
      {shown === TIME && (
        <form className="grid gap-3" onSubmit={submit}>
          <TimeFields typed={time} onType={setTyped} />
          {toSave && (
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
