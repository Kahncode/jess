// The rarer parts of the Repeat form (plan-item-1-repeat.js), each shown once asked for: a time of day, the days of the
// week or of the month, the months, and when it ends.

import { LinkButton } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { DayPicks } from "@/routes/windows/fields";
import { pressed } from "@/routes/windows/typed";
import { useFormat } from "@/shell/format";
import { LAST, type MonthDay } from "../repeat-rule";
import { monthName, NTHS } from "../repeats";
import { Field } from "./panels";
import {
  dayFrom,
  type Ends,
  monthOf,
  type SetValues,
  type Values,
  weekdayOf,
} from "./repeat-draft";

const WEEKDAYS = [0, 1, 2, 3, 4];
const DATES = Array.from({ length: 31 }, (_, at) => at + 1);
const MONTHS = Array.from({ length: 12 }, (_, at) => at + 1);

interface PartProps {
  values: Values;
  set: SetValues;
}

/** Its time, beside how often. */
export function AtField({ values, set }: PartProps) {
  if (values.at === null) return null;
  return (
    <Field
      label="At"
      type="time"
      short
      required={false}
      value={values.at}
      onValue={(at) => {
        set({ at });
      }}
    />
  );
}

function Toggle({
  on,
  name,
  children,
  onToggle,
}: {
  on: boolean;
  name: string;
  children: React.ReactNode;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      className={on ? "btn sm p-on" : "btn sm"}
      aria-label={name}
      aria-pressed={on}
      onClick={onToggle}
    >
      {children}
    </button>
  );
}

function WeekDays({ days, set }: { days: number[]; set: SetValues }) {
  return (
    <DayPicks
      label="On"
      chosen={days}
      onToggle={(day) => {
        set({ days: pressed(days, day) });
      }}
    />
  );
}

function Months({ values, set }: PartProps) {
  const format = useFormat();
  return (
    <div className="grid gap-1">
      <span className="label">In</span>
      <div className="day-pick" role="group" aria-label="In">
        {MONTHS.map((month) => {
          const name = monthName(format, month);
          return (
            <Toggle
              key={month}
              on={values.months.includes(month)}
              name={name}
              onToggle={() => {
                set({ months: pressed(values.months, month) });
              }}
            >
              {name}
            </Toggle>
          );
        })}
      </div>
    </div>
  );
}

function Dates({ dates, set }: { dates: number[]; set: SetValues }) {
  return (
    <div className="p-dates" role="group" aria-label="Days of the month">
      {[...DATES, LAST].map((date) => (
        <Toggle
          key={date}
          on={dates.includes(date)}
          name={date === LAST ? "The last day" : String(date)}
          onToggle={() => {
            set({ day: { by: "dates", dates: pressed(dates, date) } });
          }}
        >
          {date === LAST ? "The last day" : date}
        </Toggle>
      ))}
    </div>
  );
}

/** "The first Monday". */
function NthWeekday({ day, set }: { day: MonthDay & { by: "weekday" }; set: SetValues }) {
  const format = useFormat();
  return (
    <div className="p-field flex flex-wrap gap-2">
      <select
        aria-label="Which one"
        value={day.nth}
        onChange={(event) => {
          set({ day: { ...day, nth: Number(event.target.value) } });
        }}
      >
        {NTHS.map(({ nth, word }) => (
          <option key={nth} value={nth}>
            The {word}
          </option>
        ))}
      </select>
      <select
        aria-label="Day of the week"
        value={day.weekday}
        onChange={(event) => {
          set({ day: { ...day, weekday: Number(event.target.value) } });
        }}
      >
        {[0, 1, 2, 3, 4, 5, 6].map((weekday) => (
          <option key={weekday} value={weekday}>
            {format.weekdayName(weekday, "long")}
          </option>
        ))}
      </select>
    </div>
  );
}

function MonthDays({ values, day, set }: PartProps & { day: MonthDay }) {
  return (
    <div className="grid gap-2">
      <div>
        <Segmented
          label="On"
          segments={[
            { id: "dates", label: "Days of the month" },
            { id: "weekday", label: "A day of the week" },
          ]}
          value={day.by}
          onChange={(by) => {
            if (by !== day.by) set({ day: dayFrom(values.from, by as MonthDay["by"]) });
          }}
        />
      </div>
      {day.by === "dates" ? (
        <Dates dates={day.dates} set={set} />
      ) : (
        <NthWeekday day={day} set={set} />
      )}
    </div>
  );
}

/** The days chosen, by how often it comes. */
export function Days({ values, set }: PartProps) {
  if (values.unit === "weeks" && values.days) return <WeekDays days={values.days} set={set} />;
  if ((values.unit !== "months" && values.unit !== "years") || !values.day) return null;
  return (
    <>
      {values.unit === "years" && <Months values={values} set={set} />}
      <MonthDays values={values} day={values.day} set={set} />
    </>
  );
}

export function EndFields({ ends, from, set }: { ends: Ends; from: string; set: SetValues }) {
  const change = (changes: Partial<Ends>) => {
    set({ ends: { ...ends, ...changes } });
  };
  return (
    <div className="p-field">
      <span className="label">Ends</span>
      <div className="p-fields flex flex-wrap gap-2">
        <Segmented
          label="Ends"
          segments={[
            { id: "never", label: "Never" },
            { id: "date", label: "On a date" },
            { id: "times", label: "After some times" },
          ]}
          value={ends.by}
          onChange={(by) => {
            change({ by: by as Ends["by"] });
          }}
        />
        {ends.by === "date" && (
          <Field
            label="Last day"
            type="date"
            short
            min={from}
            value={ends.on}
            onValue={(on) => {
              change({ on });
            }}
          />
        )}
        {ends.by === "times" && (
          <Field
            label="Times"
            type="number"
            short
            min={1}
            max={1000}
            value={ends.times}
            onValue={(times) => {
              change({ times });
            }}
          />
        )}
      </div>
    </div>
  );
}

/** The choice of days, by how often: to ask for it, or go back to the day it starts on. */
function daysLinks({ unit, days, day, months, from }: Values): [string, Partial<Values>][] {
  if (unit === "days" || !from) return [];
  if (unit === "weeks") {
    const links: [string, Partial<Values>][] = [];
    if (!days) links.push(["Choose the days", { days: [weekdayOf(from)] }]);
    if (days?.join() !== WEEKDAYS.join()) links.push(["Monday to Friday", { days: WEEKDAYS }]);
    if (days) links.push(["Only the day it starts on", { days: null }]);
    return links;
  }
  if (day) return [["Only the day it starts on", { day: null, months: [] }]];
  const chosen = { day: dayFrom(from, "dates") };
  if (unit === "months") return [["Choose the days", chosen]];
  const inMonths = months.length ? months : [monthOf(from)];
  return [["Choose the months and days", { ...chosen, months: inMonths }]];
}

/** What can be added, or taken away: "Choose the days · Set a time · Set when it ends". */
export function MoreLinks({ values, set }: PartProps) {
  const schedule = values.kind === "schedule";
  const links: [string, Partial<Values>][] = [
    ...(schedule ? daysLinks(values) : []),
    values.at === null ? ["Set a time", { at: "09:00" }] : ["No set time", { at: null }],
  ];
  if (schedule && !values.ends)
    links.push(["Set when it ends", { ends: { by: "times", on: "", times: "10" } }]);
  return (
    <p className="small flex flex-wrap gap-x-4 gap-y-2">
      {links.map(([label, changes]) => (
        <LinkButton
          key={label}
          onClick={() => {
            set(changes);
          }}
        >
          {label}
        </LinkButton>
      ))}
    </p>
  );
}
