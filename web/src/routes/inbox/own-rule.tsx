// Beside the card of a rule in your own words: seven days of yours, with the times it rules out and what is planned
// there now (features §7). As it was when Jess asked.

import type { Schemas } from "@/api/client";
import { Line, Lines } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { MODES } from "@/routes/rules/words";
import { useFormat } from "@/shell/format";

type Day = Schemas["RuledDay"];

interface Shown {
  starts_at: string;
  ends_at: string;
  text: string;
  /** What the rule changes, not only what is there. */
  changed: boolean;
}

function ruledOut({ modes, rather_not }: Day["ruled_out"][number]): string {
  const names = modes.map((mode) => MODES[mode as Schemas["Mode"]]).join(", ");
  const said = rather_not ? "Rather nothing" : "Nothing planned";
  return names ? `${said}: ${names}` : said;
}

function linesOf(day: Day): Shown[] {
  return [
    ...day.ruled_out.map((each) => ({ ...each, text: ruledOut(each), changed: true })),
    ...day.events.map((each) => ({ ...each, text: each.title || "Busy", changed: false })),
    ...day.planned.map((each) => ({
      ...each,
      text: each.against ? `${each.title} would move` : each.title,
      changed: each.against,
    })),
  ].sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
}

function DayLines({ day, format }: { day: Day; format: Formatter }) {
  const lines = linesOf(day);
  if (!lines.length) return null;
  const name = format.shortDay(`${day.day}T12:00:00`);
  return (
    <section aria-label={name}>
      <p className="label">{name}</p>
      <Lines>
        {lines.map(({ text, starts_at: from, ends_at: to, changed }, i) => (
          <Line
            key={`${from}:${String(i)}`}
            main={changed ? <b>{text}</b> : text}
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

/** Beside the card open, when it asks to follow a rule in your own words. */
export function OwnRuleAside({ card }: { card: Card }) {
  const format = useFormat();
  const rule = besideOf(card, "own_rule");
  if (!rule) return null;
  const changes = rule.week.some((day) => linesOf(day).some(({ changed }) => changed));
  return (
    <aside className="inbox-aside">
      <Part title="Your week with it">
        {!changes && <p className="muted">It changes nothing in these seven days.</p>}
        {rule.week.map((day) => (
          <DayLines key={day.day} day={day} format={format} />
        ))}
      </Part>
    </aside>
  );
}
