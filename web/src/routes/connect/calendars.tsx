// An account's calendars, in the colors you set at its provider (setup-0-google.js).

import { Line, Lines } from "@/components/surfaces";
import type { Connection } from "@/routes/connect/data";
import { Section } from "@/routes/settings/section";

type Calendar = Connection["calendars"][number];

function noteOf(calendar: Calendar, travel: boolean): string | undefined {
  if (calendar.jess) return "Mine, for your planned tasks";
  if (calendar.main) return travel ? "Your main one. Travel time goes here" : "Your main one";
  if (calendar.role === "writer") return "Shared with you";
  return calendar.role === "free_busy" ? "Shared with you, only when it is busy" : undefined;
}

/** The Jess calendar takes the accent, as everything of Jess's. */
function Swatch({ calendar }: { calendar: Calendar }) {
  const color = calendar.jess ? "var(--accent)" : (calendar.color ?? "var(--ink-muted)");
  return <span className="swatch" aria-hidden="true" style={{ background: color }} />;
}

export function Calendars({ connection }: { connection: Connection }) {
  const travel = connection.granted.includes("own_events_write");
  // The Jess calendar last
  const calendars = [...connection.calendars].sort((a, b) => Number(a.jess) - Number(b.jess));
  if (!calendars.length) return null;
  return (
    <Section
      title="Calendars"
      about="All of them count when I plan. The colors are the ones you set in Google."
    >
      <Lines>
        {calendars.map((calendar) => (
          <Line
            key={calendar.id}
            main={
              <span className="flex items-center gap-2">
                <Swatch calendar={calendar} />
                <span>
                  {calendar.name}
                  {noteOf(calendar, travel) && (
                    <>
                      <br />
                      <span className="small muted">{noteOf(calendar, travel)}</span>
                    </>
                  )}
                </span>
              </span>
            }
          />
        ))}
      </Lines>
    </Section>
  );
}
