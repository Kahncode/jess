// The Remind me form (plan-item-1-repeat.js, features §3): at a time, from a quick pick or a day and time, or when
// another item is done, with a latest date. It comes in the Inbox; its line is what Jess says back.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { useFormat } from "@/shell/format";
import { type Detail, isGoal, type Item, itemsQuery } from "../data";
import { addUnits } from "../repeats";
import { OPEN } from "../statuses";
import { type ReminderWhen, useTimeWrites } from "../time-writes";
import type { More } from "./more";
import { Field } from "./panels";

type Kind = "at" | "condition";

const REFUSED: Record<string, string> = {
  in_the_past: "That time has passed. Pick a later one.",
  no_due_date: "It has no due date, so there is no day before it.",
  condition_met: "That's done already, so I'd remind you now.",
  closed: "It's finished, so I don't remind you of it.",
};

/** A local day and time, as the moment the API takes. */
const moment = (day: string, time: string) => new Date(`${day}T${time}`).toISOString();
const pad = (n: number) => String(n).padStart(2, "0");

/** The next whole hour, today; tomorrow 09:00 once the day is over. */
function soon(now: Date, today: string, tomorrow: string): { day: string; time: string } {
  const hour = now.getHours() + 1;
  return hour < 24 ? { day: today, time: `${pad(hour)}:00` } : { day: tomorrow, time: "09:00" };
}

function useSend(item: Detail, close: () => void) {
  const writes = useTimeWrites();
  const [failed, setFailed] = useState<string | null>(null);
  const send = (when: ReminderWhen) => {
    setFailed(null);
    writes.remind(item.id, when).then(close, (error: unknown) => {
      const code = error instanceof ApiError ? (error.code ?? "") : "";
      setFailed(REFUSED[code] ?? "That didn't go through. Try again.");
    });
  };
  return { send, failed };
}

interface Values {
  day: string;
  time: string;
  /** The item whose being done reminds you; empty: the first offered. */
  item: string;
  latest: string;
}

type Set = (changes: Partial<Values>) => void;

function initial(format: Formatter): Values {
  const now = new Date();
  const today = format.dayKey(now);
  const { day, time } = soon(now, today, addUnits(today, 1, "days"));
  return { day, time, item: "", latest: addUnits(today, 7, "days") };
}

/** One tap each: tomorrow morning, in an hour, and a day before it's due when it has a date. */
function picks(format: Formatter, item: Detail): [string, ReminderWhen][] {
  const now = new Date();
  const tomorrow = addUnits(format.dayKey(now), 1, "days");
  const found: [string, ReminderWhen][] = [
    ["Tomorrow 09:00", { kind: "at", at: moment(tomorrow, "09:00") }],
    ["In an hour", { kind: "at", at: new Date(now.getTime() + 60 * 60 * 1000).toISOString() }],
  ];
  if (item.due !== null || item.occurrence !== null)
    found.push(["A day before it's due", { kind: "before_due", days_before: 1, at: "09:00" }]);
  return found;
}

function AtATime(props: {
  item: Detail;
  values: Values;
  set: Set;
  send: (when: ReminderWhen) => void;
}) {
  const { item, values, set, send } = props;
  const format = useFormat();
  return (
    <>
      <div className="flex flex-wrap gap-2">
        {picks(format, item).map(([label, when]) => (
          <Button
            key={label}
            small
            onClick={() => {
              send(when);
            }}
          >
            {label}
          </Button>
        ))}
      </div>
      <div className="p-fields flex flex-wrap gap-2">
        <Field
          label="Day"
          type="date"
          short
          value={values.day}
          autoFocus
          onValue={(day) => {
            set({ day });
          }}
        />
        <Field
          label="Time"
          type="time"
          short
          value={values.time}
          onValue={(time) => {
            set({ time });
          }}
        />
      </div>
      <p className="small muted">It comes in your Inbox, even if I was offline at that time.</p>
    </>
  );
}

/** The open items it can wait for: those beside it first. */
function useOthers(item: Detail) {
  const { data: items = [] } = useQuery(itemsQuery(false));
  const others = items.filter((i) => i.id !== item.id && !isGoal(i) && OPEN.includes(i.status));
  const beside = (i: (typeof others)[number]) =>
    i.parent_id !== null && i.parent_id === item.parent_id;
  return [...others.filter(beside), ...others.filter((i) => !beside(i))];
}

function WhenDone({ others, values, set }: { others: Item[]; values: Values; set: Set }) {
  return (
    <>
      <div className="p-fields flex flex-wrap gap-2">
        <label className="p-field">
          <span className="label">When</span>
          <select
            required
            autoFocus
            value={values.item || (others[0]?.id ?? "")}
            onChange={(event) => {
              set({ item: event.target.value });
            }}
          >
            {others.map((other) => (
              <option key={other.id} value={other.id}>
                {other.title} is done
              </option>
            ))}
          </select>
        </label>
        <Field
          label="Or at the latest"
          type="date"
          short
          value={values.latest}
          onValue={(latest) => {
            set({ latest });
          }}
        />
      </div>
      <p className="small muted">Whichever comes first. It comes in your Inbox.</p>
    </>
  );
}

/** What the fields ask for; null while one is empty. */
function whenOf(kind: Kind, values: Values, others: Item[]): ReminderWhen | null {
  if (kind === "at")
    return values.day && values.time ? { kind: "at", at: moment(values.day, values.time) } : null;
  const id = values.item || others[0]?.id;
  if (!id || !values.latest) return null;
  return {
    kind: "condition",
    condition: { kind: "items.status", item_id: id, status: "done" },
    deadline: moment(values.latest, "09:00"),
  };
}

export function RemindPanel({ item, more }: { item: Detail; more: More }) {
  const format = useFormat();
  const others = useOthers(item);
  const [kind, setKind] = useState<Kind>("at");
  const [values, setValues] = useState(() => initial(format));
  const set: Set = (changes) => {
    setValues({ ...values, ...changes });
  };
  const close = () => {
    more.setPanel(null);
  };
  const { send, failed } = useSend(item, close);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const when = whenOf(kind, values, others);
    if (when) send(when);
  };
  return (
    <form className="card" aria-label="Remind me" onSubmit={submit}>
      <h3>Remind me</h3>
      <div>
        <Segmented
          label="When to remind you"
          segments={[
            { id: "at", label: "At a time" },
            { id: "condition", label: "When something happens" },
          ]}
          value={kind}
          onChange={(id) => {
            setKind(id as Kind);
          }}
        />
      </div>
      {kind === "at" ? (
        <AtATime item={item} values={values} set={set} send={send} />
      ) : (
        <WhenDone others={others} values={values} set={set} />
      )}
      {failed && <Warning>{failed}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="remind">
          Remind me
        </Button>
        <Button action="close" onClick={close}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
