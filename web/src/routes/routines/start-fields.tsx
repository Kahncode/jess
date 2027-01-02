// When a routine starts, to choose (jess-automations.js): following your hours, at a time you set on days you choose, or
// when something happens. On the page of one that is there, and of a new one.

import { useId } from "react";

import { Field } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { DayPicks } from "@/routes/windows/fields";
import { pressed, useDays } from "@/routes/windows/typed";
import { EventFields } from "./event-fields";
import { choices, FOLLOWS, type Follows, type TypedTime } from "./schedule";
import type { TypedStart, Way } from "./starts";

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
function TimeFields({ typed, onType }: TimeProps) {
  const several = ["days", "first", "quarter"].includes(typed.every);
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

/** What it follows, to choose. */
function PickFollows({
  chosen,
  onPick,
}: {
  chosen: Follows | null;
  onPick: (follows: Follows) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="What it follows">
      {(Object.keys(FOLLOWS) as Follows[]).map((follows) => (
        <button
          key={follows}
          type="button"
          className="pick"
          aria-pressed={follows === chosen}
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

const WAYS: { id: Way; label: string }[] = [
  { id: "follows_hours", label: "Follows my hours" },
  { id: "at_time", label: "At a time I set" },
  { id: "when_happens", label: "When something happens" },
];

export interface StartFieldsProps {
  typed: TypedStart;
  onType: (typed: TypedStart) => void;
  /** In the place of which of your hours it follows: why it runs then. */
  followed?: string | undefined;
}

export function StartFields({ typed, onType, followed }: StartFieldsProps) {
  const { way } = typed;
  return (
    <>
      <div>
        <Segmented
          label="When it runs"
          segments={WAYS}
          value={way}
          onChange={(id) => {
            onType({ ...typed, way: id as Way });
          }}
        />
      </div>
      {way === "follows_hours" &&
        (followed ? (
          <p className="muted">{followed}</p>
        ) : (
          <PickFollows
            chosen={typed.follows}
            onPick={(follows) => {
              onType({ ...typed, follows });
            }}
          />
        ))}
      {way === "at_time" && (
        <TimeFields
          typed={typed.time}
          onType={(time) => {
            onType({ ...typed, time });
          }}
        />
      )}
      {way === "when_happens" && (
        <EventFields
          typed={typed.event}
          onType={(event) => {
            onType({ ...typed, event });
          }}
        />
      )}
    </>
  );
}
