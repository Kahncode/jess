// The Repeat form (plan-item-1-repeat.js, D55, D56): on a schedule, every so many units from a date, with what a
// missed one does and where its times are; or some time after it was last done. The next dates are said back before
// it is saved.

import { type SubmitEvent, useState } from "react";

import { ApiError } from "@/api/client";
import { Button, LinkButton } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { deviceTimeZone } from "@/lib/format";
import { useFormat } from "@/shell/format";
import { ZoneSelect } from "@/routes/settings/zone-select";
import type { Detail } from "../data";
import {
  addUnits,
  datesFrom,
  everyOf,
  lastDone,
  onDay,
  ruleFor,
  type Unit,
  UNITS,
} from "../repeats";
import { type Repeat, useTimeWrites } from "../time-writes";
import type { More } from "./more";
import { Field } from "./panels";

type Kind = Repeat["kind"];
type IfMissed = "still_needed" | "skip";

interface Values {
  kind: Kind;
  every: string;
  unit: Unit;
  from: string;
  ifMissed: IfMissed;
  /** Null: its times follow where you are. */
  zone: string | null;
}

const MISSED_NOTES: Record<IfMissed, string> = {
  still_needed: "It stays, marked late, until you do it. The next one keeps its date.",
  skip: "When the next one comes, a missed one is skipped.",
};

const REFUSED: Record<string, string> = {
  no_time_zone: "Your home time zone isn't set. Set it in Settings, or use one time zone here.",
  closed: "It's finished, so it can't repeat. Open it again first.",
};

/** The form as the item repeats now, or every week from today. */
function initial(item: Detail, today: string): Values {
  const series = item.repeat.series;
  const often = series?.rule ? everyOf(series.rule) : null;
  return {
    kind: series?.kind ?? "schedule",
    every: String(series?.every ?? often?.every ?? 1),
    unit: series?.unit ?? often?.unit ?? "weeks",
    from: series?.kind === "schedule" ? series.starts_on : today,
    ifMissed: series?.if_missed ?? "still_needed",
    zone: series?.zone_mode === "fixed" ? series.time_zone : null,
  };
}

function toRepeat(item: Detail, values: Values): Repeat {
  const every = Number(values.every);
  const zone = values.zone
    ? { zone_mode: "fixed" as const, time_zone: values.zone }
    : { zone_mode: "follows_me" as const };
  const at = item.repeat.series?.at ?? null;
  if (values.kind === "after_done")
    return { kind: "after_done", every, unit: values.unit, at, ...zone };
  const rule = ruleFor(every, values.unit);
  return {
    kind: "schedule",
    rule,
    starts_on: values.from,
    if_missed: values.ifMissed,
    at,
    ...zone,
  };
}

function EveryFields({
  values,
  set,
  children,
}: {
  values: Values;
  set: (changes: Partial<Values>) => void;
  children: React.ReactNode;
}) {
  return (
    <div className="p-fields flex flex-wrap gap-2">
      <Field
        label="Every"
        type="number"
        short
        min={1}
        max={1000}
        value={values.every}
        autoFocus
        onValue={(every) => {
          set({ every });
        }}
      />
      <label className="p-field">
        <select
          aria-label="Unit"
          value={values.unit}
          onChange={(event) => {
            set({ unit: event.target.value as Unit });
          }}
        >
          {UNITS.map((unit) => (
            <option key={unit.id} value={unit.id}>
              {unit.label}
            </option>
          ))}
        </select>
      </label>
      {children}
    </div>
  );
}

/** "Next: Mon 14/12/26, then 14/12/28. Times are where you are." */
function Where({ values, set }: { values: Values; set: (changes: Partial<Values>) => void }) {
  const format = useFormat();
  const today = format.dayKey(new Date());
  const every = Number(values.every);
  const next =
    every >= 1 && values.from ? datesFrom(values.from, every, values.unit, today, 2) : [];
  const said = next.length ? `Next: ${next.map((d) => onDay(format, d)).join(", then ")}. ` : "";
  if (!values.zone)
    return (
      <p className="small muted">
        {said}Times are where you are.{" "}
        <LinkButton
          onClick={() => {
            set({ zone: deviceTimeZone() });
          }}
        >
          Use one time zone
        </LinkButton>
      </p>
    );
  return (
    <div className="grid gap-2">
      <p className="small muted">
        {said}Times are in {format.zoneName(values.zone)}, wherever you are.{" "}
        <LinkButton
          onClick={() => {
            set({ zone: null });
          }}
        >
          Follow where I am
        </LinkButton>
      </p>
      <ZoneSelect
        label="Time zone"
        value={values.zone}
        onChange={(zone) => {
          set({ zone });
        }}
      />
    </div>
  );
}

function Schedule({ values, set }: { values: Values; set: (changes: Partial<Values>) => void }) {
  return (
    <>
      <EveryFields values={values} set={set}>
        <Field
          label="From"
          type="date"
          short
          value={values.from}
          onValue={(from) => {
            set({ from });
          }}
        />
      </EveryFields>
      <div className="p-field">
        <span className="label">If one is missed</span>
        <div>
          <Segmented
            label="If one is missed"
            segments={[
              { id: "still_needed", label: "Still needed" },
              { id: "skip", label: "Skip it" },
            ]}
            value={values.ifMissed}
            onChange={(id) => {
              set({ ifMissed: id as IfMissed });
            }}
          />
        </div>
        <span className="small muted">{MISSED_NOTES[values.ifMissed]}</span>
      </div>
      <Where values={values} set={set} />
    </>
  );
}

/** "Last done 05/10/26, so the next is about 05/10/27." */
function AfterDone({
  item,
  values,
  set,
}: {
  item: Detail;
  values: Values;
  set: (changes: Partial<Values>) => void;
}) {
  const format = useFormat();
  const last = lastDone(format, item.repeat.occurrences);
  const every = Number(values.every);
  const next = last && every >= 1 ? onDay(format, addUnits(last, every, values.unit)) : null;
  const when = last
    ? `Last done ${onDay(format, last)}, so the next is about ${next ?? "…"}.`
    : "Not done yet, so the first is today.";
  return (
    <>
      <EveryFields values={values} set={set}>
        <span className="p-unit muted">after you last did it</span>
      </EveryFields>
      <p className="small muted">
        {when} There is only ever one: the next counts from the day you tick it.
      </p>
    </>
  );
}

function KindSwitch({ values, set }: { values: Values; set: (changes: Partial<Values>) => void }) {
  return (
    <div>
      <Segmented
        label="How it repeats"
        segments={[
          { id: "schedule", label: "On a schedule" },
          { id: "after_done", label: "After I last did it" },
        ]}
        value={values.kind}
        onChange={(kind) => {
          set({ kind: kind as Kind });
        }}
      />
    </div>
  );
}

export function RepeatPanel({ item, more }: { item: Detail; more: More }) {
  const format = useFormat();
  const writes = useTimeWrites();
  const [values, setValues] = useState(() => initial(item, format.dayKey(new Date())));
  const [failed, setFailed] = useState<string | null>(null);
  const set = (changes: Partial<Values>) => {
    setValues({ ...values, ...changes });
  };
  const close = () => {
    more.setPanel(null);
  };
  const repeat = (event: SubmitEvent) => {
    event.preventDefault();
    setFailed(null);
    writes.repeat(item.id, toRepeat(item, values)).then(close, (error: unknown) => {
      const code = error instanceof ApiError ? (error.code ?? "") : "";
      setFailed(REFUSED[code] ?? "That didn't go through. Try again.");
    });
  };
  return (
    <form className="card" aria-label="Repeat" onSubmit={repeat}>
      <h3>Repeat</h3>
      <KindSwitch values={values} set={set} />
      {values.kind === "schedule" ? (
        <Schedule values={values} set={set} />
      ) : (
        <AfterDone item={item} values={values} set={set} />
      )}
      {failed && <Warning>{failed}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="repeat">
          Repeat
        </Button>
        <Button action="close" onClick={close}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
