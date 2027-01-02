// The fields of each kind of rule: the same to change one and to add one.

import { useQuery } from "@tanstack/react-query";

import { Field } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { windowsQuery } from "@/routes/windows/data";
import { DayPicks, TimeFields } from "@/routes/windows/fields";
import { pressed } from "@/routes/windows/typed";
import type { Kind } from "./data";
import type { Draft } from "./draft";

interface FieldsProps {
  draft: Draft;
  set: (changes: Partial<Draft>) => void;
}

function NumberField({
  label,
  value,
  most,
  onValue,
}: {
  label: string;
  value: string;
  most: number;
  onValue: (value: string) => void;
}) {
  return (
    <Field
      label={label}
      type="number"
      inputMode="numeric"
      min={0}
      max={most}
      value={value}
      onChange={(event) => {
        onValue(event.target.value);
      }}
    />
  );
}

type Typed = Pick<Draft, "hours" | "minutes">;

/** A length, in hours and minutes. */
export function Length({
  draft,
  set,
  most,
}: {
  draft: Typed;
  set: (changes: Partial<Typed>) => void;
  most: number;
}) {
  return (
    <div className="flex flex-wrap gap-3">
      <NumberField
        label="Hours"
        value={draft.hours}
        most={most}
        onValue={(hours) => {
          set({ hours });
        }}
      />
      <NumberField
        label="Minutes"
        value={draft.minutes}
        most={most * 60}
        onValue={(minutes) => {
          set({ minutes });
        }}
      />
    </div>
  );
}

function Breaks({ draft, set, label }: FieldsProps & { label: string }) {
  return (
    <NumberField
      label={label}
      value={draft.breaks}
      most={60}
      onValue={(breaks) => {
        set({ breaks });
      }}
    />
  );
}

function Days({ draft, set, label }: FieldsProps & { label: string }) {
  return (
    <DayPicks
      label={label}
      chosen={draft.days}
      onToggle={(day) => {
        set({ days: pressed(draft.days, day) });
      }}
    />
  );
}

/** Your windows, to press on and off. */
export function WindowPicks({
  chosen,
  onChange,
}: {
  chosen: readonly string[];
  onChange: (chosen: string[]) => void;
}) {
  const { data: windows = [] } = useQuery(windowsQuery);
  const toggle = (id: string) => {
    onChange(chosen.includes(id) ? chosen.filter((each) => each !== id) : [...chosen, id]);
  };
  return (
    <div className="grid gap-1">
      <span className="label">In your windows</span>
      <div className="day-pick" role="group" aria-label="In your windows">
        {windows.map(({ id, name }) => (
          <button
            key={id}
            type="button"
            className={chosen.includes(id) ? "btn sm p-on" : "btn sm"}
            aria-pressed={chosen.includes(id)}
            onClick={() => {
              toggle(id);
            }}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}

function DayLimit({ draft, set }: FieldsProps) {
  const times = (
    <TimeFields
      times={draft.times}
      onChange={(next) => {
        set({ times: next });
      }}
    />
  );
  return (
    <>
      <div>
        <Segmented
          label="What it counts"
          segments={[
            { id: "time", label: "Time" },
            { id: "tasks", label: "Tasks" },
          ]}
          value={draft.counts}
          onChange={(id) => {
            set({ counts: id === "tasks" ? "tasks" : "time" });
          }}
        />
      </div>
      {draft.counts === "time" ? (
        <Length draft={draft} set={set} most={24} />
      ) : (
        <NumberField
          label="Tasks"
          value={draft.tasks}
          most={100}
          onValue={(tasks) => {
            set({ tasks });
          }}
        />
      )}
      <div>
        <Segmented
          label="When"
          segments={[
            { id: "whole", label: "The whole day" },
            { id: "part", label: "A part of it" },
          ]}
          value={draft.part}
          onChange={(id) => {
            set({ part: id === "part" ? "part" : "whole" });
          }}
        />
      </div>
      {draft.part === "part" && times}
    </>
  );
}

export function RuleFields({ kind, draft, set }: FieldsProps & { kind: Kind }) {
  const props = { draft, set };
  switch (kind) {
    case "hours":
      return (
        <>
          <WindowPicks
            chosen={draft.windows}
            onChange={(windows) => {
              set({ windows });
            }}
          />
          <Days {...props} label="Only on" />
        </>
      );
    case "no_go":
    case "preferred":
      return (
        <>
          <TimeFields
            times={draft.times}
            onChange={(times) => {
              set({ times });
            }}
          />
          <Days {...props} label="On these days, or every day with none" />
        </>
      );
    case "limit_day":
      return (
        <>
          <DayLimit {...props} />
          <Days {...props} label="On these days, or every day with none" />
        </>
      );
    case "limit_week":
      return <Length {...props} most={168} />;
    case "longest_without_break":
      return (
        <>
          <Length {...props} most={24} />
          <Breaks {...props} label="Then a break of, in minutes" />
        </>
      );
    case "break_per_hour":
      return <Breaks {...props} label="Minutes" />;
    default:
      return <Length {...props} most={24} />;
  }
}
