// The Week (features §19b, plan-week.js): your events from every account and the blocks planned around them. On a
// computer, seven days beside what is open; on a phone, one day, and what you open over it. Its other tab is the
// week's objectives (objectives/).

import { type ReactNode, useEffect } from "react";

import { Button } from "@/components/button";
import { Day, Week } from "@/components/week";
import { useFormat } from "@/shell/format";
import { Details, DETAILS_ID } from "./details";
import { weekProps } from "./draw";
import { Notices } from "./notices";
import { ObjectivesScreen } from "./objectives/screen";
import { Moves, Swiped, Tabs, TitleBar } from "./parts";
import type { WeekSearch } from "./search";
import { useWeek, type WeekState } from "./use-week";
import { dayName } from "./words";

function useCalendar(week: WeekState) {
  const format = useFormat();
  const { entries, days, clashes, unread } = week;
  const shown = { entries, days, clashes, unsure: unread.length > 0 };
  return {
    ...weekProps(shown, format, week.now),
    open: week.opened?.id,
    onOpen: week.open,
  };
}

function Computer({ week }: { week: WeekState }) {
  const calendar = useCalendar(week);
  return (
    <div className="p-split calendar">
      <Swiped moves={week} className="p-scroller">
        <TitleBar shown={week} tab="calendar" moves={week} />
        <Week {...calendar} />
      </Swiped>
      <div className="p-scroller p-pane" role="region" aria-label="Details">
        <Notices week={week} />
        {week.opened ? (
          <Details
            entry={week.opened}
            now={week.now}
            clashes={week.clashes}
            quiet={week.unread.length > 0}
          />
        ) : (
          week.query.data && <p className="muted">Nothing this week.</p>
        )}
      </div>
    </div>
  );
}

/** The week's days, to go to one. */
function Strip({ week }: { week: WeekState }) {
  const format = useFormat();
  return (
    <div className="p-strip" role="group" aria-label="Days">
      {week.week.map((day) => {
        const { letter, number } = format.columnDay(day);
        return (
          <button
            key={day}
            type="button"
            aria-pressed={day === week.day}
            aria-label={dayName(format, day)}
            onClick={() => {
              week.goTo(day);
            }}
          >
            <span>{letter}</span>
            <b className="num">{number}</b>
          </button>
        );
      })}
    </div>
  );
}

/** What is open, over the day: it takes the focus, and gives it back to what opened it. */
function Sheet({ week, children }: { week: WeekState; children: ReactNode }) {
  const { close } = week;
  const id = week.opened?.id;
  useEffect(() => {
    document.getElementById(DETAILS_ID)?.focus({ preventScroll: true });
    return () => {
      document
        .querySelector<HTMLElement>(`[data-entry="${CSS.escape(id ?? "")}"]`)
        ?.focus({ preventScroll: true });
    };
  }, [id]);
  return (
    <section
      className="p-sheet"
      aria-labelledby={DETAILS_ID}
      onKeyDown={(event) => {
        if (event.key === "Escape") close();
      }}
    >
      <Button small square action="close" aria-label="Close" onClick={close} />
      {children}
    </section>
  );
}

function Phone({ week }: { week: WeekState }) {
  const format = useFormat();
  const calendar = useCalendar(week);
  const at = `${week.day}T12:00:00`;
  return (
    <Swiped moves={week} className="p-phone-day">
      <Tabs shown={week} tab="calendar" />
      <Strip week={week} />
      <Notices week={week} />
      <div className="p-titlebar">
        <div className="grow">
          <h1 aria-live="polite">{format.weekday(at)}</h1>
          <p className="small muted num">
            {format.date(at)}
            {week.day === week.today && ", today"}
          </p>
        </div>
        <Moves moves={week} step="Day" keys />
      </div>
      <Day {...calendar} />
      {week.opened && (
        <Sheet week={week}>
          <Details
            entry={week.opened}
            now={week.now}
            clashes={week.clashes}
            quiet={week.unread.length > 0}
          />
        </Sheet>
      )}
    </Swiped>
  );
}

function CalendarScreen({ search }: { search: WeekSearch }) {
  const week = useWeek(search);
  return week.phone ? <Phone week={week} /> : <Computer week={week} />;
}

export function WeekScreen({ search }: { search: WeekSearch }) {
  return search.tab === "objectives" ? (
    <ObjectivesScreen search={search} />
  ) : (
    <CalendarScreen search={search} />
  );
}
