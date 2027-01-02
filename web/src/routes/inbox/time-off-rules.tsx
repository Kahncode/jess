// Beside the card of the rules for your time off: the day before, a typical one and the day you are back, as the planner
// would make them (features §7b). As it was when Jess asked.

import type { Schemas } from "@/api/client";
import { Line, Lines } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

type Day = Schemas["OffDay"];

const WHICH: Record<Day["which"], string> = {
  before: "The day before",
  typical: "A typical day off",
  back: "The day you're back",
};

function linesOf(day: Day) {
  return [
    ...day.closed.map((each) => ({ ...each, text: "Off, nothing planned", about: true })),
    ...day.open.map((each) => ({ ...each, text: "Open to what your rules allow", about: true })),
    ...day.events.map((each) => ({ ...each, text: each.title || "Busy", about: false })),
    ...day.planned.map((each) => ({ ...each, text: each.title, about: false })),
  ].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
}

function DayLines({ day, format }: { day: Day; format: Formatter }) {
  const name = `${WHICH[day.which]}, ${format.shortDay(`${day.day}T12:00:00`)}`;
  const lines = linesOf(day);
  return (
    <section aria-label={name}>
      <p className="label">{name}</p>
      {!lines.length && <p className="muted">Nothing planned yet.</p>}
      <Lines>
        {lines.map(({ text, starts_at: from, ends_at: to, about }, i) => (
          <Line
            key={`${from}:${String(i)}`}
            main={about ? <span className="muted">{text}</span> : text}
            end={
              <span className="small muted num">
                {format.time(from)} to {format.time(to)}
              </span>
            }
          />
        ))}
      </Lines>
    </section>
  );
}

/** Beside the card open, when it asks what is still fine while you are off. */
export function TimeOffRulesAside({ card }: { card: Card }) {
  const format = useFormat();
  const rules = besideOf(card, "time_off_rules");
  if (!rules?.days.length) return null;
  return (
    <aside className="inbox-aside">
      <Part title="Your days with these rules">
        {rules.days.map((day) => (
          <DayLines key={day.which} day={day} format={format} />
        ))}
      </Part>
    </aside>
  );
}
