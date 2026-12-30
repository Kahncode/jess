// What a key of another agent may do, where, and until when (setup-agents.js): in the form that makes one, and on its
// page, where each change is saved at once.

import { useQuery } from "@tanstack/react-query";

import { Field } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import type { AgentKey } from "@/routes/settings/agents-data";
import { Section } from "@/routes/settings/parts";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

export type Rights = Pick<AgentKey, "can_read" | "can_add" | "can_update" | "trusted">;

const rows = (trusted: boolean): [keyof Rights, string, string][] => [
  ["can_read", "Read", "Tasks, projects, goals and their notes"],
  ["can_add", "Add", trusted ? "What it adds is there at once" : "What it adds waits for your yes"],
  ["can_update", "Update", "Say what is done, or that it is working on it"],
  [
    "trusted",
    "Trust what it writes",
    "What it adds doesn't wait for you, and I read its words as your own",
  ],
];

export function RightsPart({
  rights,
  onChange,
}: {
  rights: Rights;
  onChange: (change: Partial<Rights>) => void;
}) {
  return (
    <Section
      title="What it may do"
      sub="It can never approve, change a setting or a rule, or see a key."
    >
      <Lines>
        {rows(rights.trusted).map(([right, name, note]) => (
          <Line
            key={right}
            main={name}
            note={note}
            end={
              <Switch
                label={name}
                on={rights[right]}
                onChange={(on) => {
                  onChange({ [right]: on });
                }}
              />
            }
          />
        ))}
      </Lines>
    </Section>
  );
}

export function SpacesPart({
  chosen,
  onChange,
}: {
  chosen: readonly string[];
  onChange: (chosen: string[]) => void;
}) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  return (
    <Section title="Where">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Where">
        {spaces.map(({ id, name }) => {
          const on = chosen.includes(id);
          return (
            <button
              key={id}
              type="button"
              className="pick"
              aria-pressed={on}
              onClick={() => {
                onChange(on ? chosen.filter((each) => each !== id) : [...chosen, id]);
              }}
            >
              {name}
            </button>
          );
        })}
      </div>
    </Section>
  );
}

export function LimitsPart({
  day,
  onDay,
  onLeave,
}: {
  /** The last day it works; null: Never; empty: a day not given yet. */
  day: string | null;
  onDay: (day: string | null) => void;
  /** The day's field is left, or Enter pressed in it. */
  onLeave?: (() => void) | undefined;
}) {
  const format = useFormat();
  return (
    <Section title="Limits">
      <span className="label">Ends on</span>
      <div>
        <Segmented
          label="Ends on"
          segments={[
            { id: "never", label: "Never" },
            { id: "day", label: "A day" },
          ]}
          value={day === null ? "never" : "day"}
          onChange={(id) => {
            if ((id === "never") !== (day === null)) onDay(id === "never" ? null : "");
          }}
        />
      </div>
      {day !== null && (
        <Field
          label="Its last day"
          type="date"
          required
          min={format.dayKey(new Date())}
          value={day}
          onChange={(event) => {
            onDay(event.target.value);
          }}
          onBlur={onLeave}
          onKeyDown={(event) => {
            if (event.key === "Enter") onLeave?.();
          }}
        />
      )}
    </Section>
  );
}
