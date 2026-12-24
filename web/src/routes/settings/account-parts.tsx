// What an account's pages share (setup-0-google.js): the page with its way back, a checked line, its calendars.

import { type ReactNode, useId } from "react";

import { Icon } from "@/components/icon";
import { Dot, Line, Lines, type Status } from "@/components/surfaces";
import type { Account } from "@/routes/settings/connections-data";
import { Section } from "@/routes/settings/section";

/** One page about an account, in the place of Connections. */
export function AccountPage({
  title,
  sub,
  back,
  onBack,
  children,
}: {
  title: string;
  sub: string;
  /** Where the way back goes: "Connections". */
  back: string;
  onBack: () => void;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section className="page confirm" aria-labelledby={heading}>
      <button type="button" className="link back" onClick={onBack}>
        <Icon name="left" />
        {back}
      </button>
      <div>
        <h2 id={heading}>{title}</h2>
        <p className="muted">{sub}</p>
      </div>
      {children}
    </section>
  );
}

/** What was found, with its mark: what works, what doesn't, and a way to fix it at its end. */
export function Check({
  status = "done",
  text,
  note,
  end,
}: {
  status?: Status;
  text: string;
  note?: string | undefined;
  end?: ReactNode;
}) {
  return (
    <Line
      wrap={Boolean(end)}
      main={
        <span className="flex items-center gap-2">
          <Dot status={status} />
          <span>
            {text}
            {note && (
              <>
                <br />
                <span className="small muted">{note}</span>
              </>
            )}
          </span>
        </span>
      }
      end={end}
    />
  );
}

type Calendar = Account["calendars"][number];

function noteOf(calendar: Calendar, travels: boolean): string | undefined {
  if (calendar.jess) return "Mine, for your planned tasks";
  if (calendar.main) return travels ? "Your main one. Travel time goes here" : "Your main one";
  return calendar.role === "owner" ? undefined : "Shared with you";
}

/** Its calendars, in their colors at Google. */
export function Calendars({ account }: { account: Account }) {
  if (!account.calendars.length) return null;
  const travels = account.granted.includes("own_events_write");
  return (
    <Section
      title="Calendars"
      about="All of them count when I plan. The colors are the ones you set in Google."
    >
      <Lines>
        {account.calendars.map((calendar) => {
          const color = calendar.jess ? "var(--accent)" : (calendar.color ?? "var(--ink-muted)");
          const note = noteOf(calendar, travels);
          return (
            <Line
              key={calendar.id}
              main={
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="size-3 flex-none rounded-[4px]"
                    style={{ background: color }}
                  />
                  <span>
                    {calendar.name}
                    {note && (
                      <>
                        <br />
                        <span className="small muted">{note}</span>
                      </>
                    )}
                  </span>
                </span>
              }
            />
          );
        })}
      </Lines>
    </Section>
  );
}
