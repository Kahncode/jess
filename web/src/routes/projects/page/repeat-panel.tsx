// The Repeat form (plan-item-1-repeat.js, D55, D56): on a schedule, every so many units from a date, with what a
// missed one does and where its times are; or some time after it was last done. The rarer parts are in
// repeat-fields.tsx. The next times of a schedule are said back before it is saved, as the server works them out.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { ApiError } from "@/api/client";
import { Button, LinkButton } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { deviceTimeZone } from "@/lib/format";
import { useFormat } from "@/shell/format";
import { ZoneSelect } from "@/routes/settings/zone-select";
import type { Detail } from "../data";
import { readRule } from "../repeat-rule";
import { addUnits, dayAndTime, lastDone, onDay, type Unit, UNITS } from "../repeats";
import { repeatTimesQuery, useTimeWrites } from "../time-writes";
import type { More } from "./more";
import { Field } from "./panels";
import {
  type IfMissed,
  initial,
  type SetValues,
  timesOf,
  toRepeat,
  type Values,
  wholeSchedule,
} from "./repeat-draft";
import { Days, EndFields, MoreLinks } from "./repeat-fields";
import { AtFields, HoursFields } from "./repeat-times-fields";

const MISSED_NOTES: Record<IfMissed, string> = {
  still_needed: "It stays, marked late, until you do it. The next one keeps its date.",
  skip: "When the next one comes, a missed one is skipped.",
};

/** The same, several times a day. */
function missedNote(ifMissed: IfMissed, aDay: number): string {
  if (aDay < 2) return MISSED_NOTES[ifMissed];
  return ifMissed === "skip"
    ? "When the next one comes, even later that day, a missed one is skipped."
    : `Each one stays, marked late, until you do it: after a missed day, there are ${String(aDay)} to do.`;
}

const REFUSED: Record<string, string> = {
  no_time_zone: "Your home time zone isn't set. Set it in Settings, or use one time zone here.",
  closed: "It's finished, so it can't repeat. Open it again first.",
};

function EveryFields({
  values,
  set,
  children,
}: {
  values: Values;
  set: SetValues;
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

/** "Next: Mon 14/12/26, then 14/12/28. " once they are known, each with its time when a day has several. */
function useNext(item: Detail, values: Values): string {
  const format = useFormat();
  const { data } = useQuery(repeatTimesQuery(item.id, wholeSchedule(values)));
  if (!data) return "";
  if (!data.length) return "It ends before it comes again. ";
  const several = timesOf(values).length > 1;
  const said = data.map(({ on, at }) => dayAndTime(format, on, several ? at : null));
  return `Next: ${said.join(", then ")}. `;
}

/** The next times, and where its times are. */
function Where({ item, values, set }: { item: Detail; values: Values; set: SetValues }) {
  const format = useFormat();
  const said = useNext(item, values);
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

function Schedule({ item, values, set }: { item: Detail; values: Values; set: SetValues }) {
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
        <AtFields values={values} set={set} />
      </EveryFields>
      {values.hours && <HoursFields values={values} hours={values.hours} set={set} />}
      <Days values={values} set={set} />
      {values.ends && <EndFields ends={values.ends} from={values.from} set={set} />}
      <MoreLinks values={values} set={set} />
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
        <span className="small muted">{missedNote(values.ifMissed, timesOf(values).length)}</span>
      </div>
      <Where item={item} values={values} set={set} />
    </>
  );
}

/** "Last done 05/10/26, so the next is about 05/10/27." */
function AfterDone({ item, values, set }: { item: Detail; values: Values; set: SetValues }) {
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
        <AtFields values={values} set={set} />
      </EveryFields>
      <MoreLinks values={values} set={set} />
      <p className="small muted">
        {when} There is only ever one: the next counts from the day you tick it.
      </p>
    </>
  );
}

function KindSwitch({ values, set }: { values: Values; set: SetValues }) {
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
          set({ kind: kind as Values["kind"] });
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
    writes.repeat(item.id, toRepeat(values)).then(close, (error: unknown) => {
      const code = error instanceof ApiError ? (error.code ?? "") : "";
      setFailed(REFUSED[code] ?? "That didn't go through. Try again.");
    });
  };
  const rule = item.repeat.series?.rule;
  return (
    <form className="card" aria-label="Repeat" onSubmit={repeat}>
      <h3>Repeat</h3>
      {rule && !readRule(rule) && (
        <Warning>It repeats in a way this form can&apos;t show. Repeat replaces it.</Warning>
      )}
      <KindSwitch values={values} set={set} />
      {values.kind === "schedule" ? (
        <Schedule item={item} values={values} set={set} />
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
