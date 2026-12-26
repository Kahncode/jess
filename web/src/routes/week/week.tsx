// The Week (features §19b, plan-week.js): your events from every account and the blocks planned around them. On a
// computer, seven days beside what is open; on a phone, one day, and what you open over it. Its other tab is the
// week's objectives (objectives/).

import { useNavigate } from "@tanstack/react-router";
import { type ReactNode, useEffect } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Day, Week } from "@/components/week";
import { useFormat } from "@/shell/format";
import { Details } from "./details";
import { weekProps } from "./draw";
import { Notices } from "./notices";
import { ObjectivesScreen } from "./objectives/screen";
import { DETAILS_ID } from "./pane-parts";
import { Moves, Swiped, Tabs, TitleBar } from "./parts";
import { LeftOutPane } from "./plan/left-out";
import { NothingLine, NothingPane } from "./plan/nothing";
import { ReplannedPane } from "./plan/replanned";
import { PlanTools } from "./plan/tools";
import type { WeekSearch } from "./search";
import { PANES } from "./use-planned";
import { useWeek, type WeekState } from "./use-week";
import { dayName, spareOf } from "./words";

function useCalendar(week: WeekState) {
  const format = useFormat();
  const { entries, days, clashes, unread, moving, planned } = week;
  const shown = { entries, days, clashes, unsure: unread.length > 0, plan: planned.days };
  return {
    ...weekProps(shown, format, week.now),
    open: week.opened?.id,
    onOpen: week.open,
    onMove: (id: string, day: string, from: number) => {
      const entry = entries.find((each) => each.id === id);
      if (entry?.kind === "jess") void moving.move(entry.block, format.moment(day, from));
    },
  };
}

/** What didn't fit and Replan, on a week that is planned. */
function Tools({ week }: { week: WeekState }) {
  const { planned, stopped, open } = week;
  if (!planned.planned) return null;
  return (
    <PlanTools
      planning={planned.planning}
      stopped={stopped}
      empty={week.pane === "nothing"}
      onLeft={() => {
        open(PANES.left);
      }}
    />
  );
}

/** What is open that is about the whole week. */
function Pane({ week }: { week: WeekState }) {
  const navigate = useNavigate();
  const { planning } = week.planned;
  if (week.pane === PANES.plan) return <ReplannedPane planning={planning} />;
  if (week.pane === PANES.left) return <LeftOutPane />;
  return (
    <NothingPane
      planning={planning}
      stopped={week.stopped}
      onObjectives={() => {
        void navigate({ to: "/week", search: { tab: "objectives" } });
      }}
    />
  );
}

function Opened({ week }: { week: WeekState }) {
  if (!week.opened) return null;
  return (
    <Details
      entry={week.opened}
      entries={week.entries}
      now={week.now}
      clashes={week.clashes}
      quiet={week.unread.length > 0}
      phone={week.phone}
      moving={week.moving}
      onOpen={week.open}
    />
  );
}

/** A week to come isn't planned yet. */
function Later({ week }: { week: WeekState }) {
  if (week.planned.planned || week.first < week.weekOfToday) return null;
  return (
    <p className="small muted">
      Only appointments and what you put here. I plan the rest once this week comes.
    </p>
  );
}

function Computer({ week }: { week: WeekState }) {
  const calendar = useCalendar(week);
  return (
    <div className="p-split calendar">
      <Swiped moves={week} className="p-scroller">
        <TitleBar shown={week} tab="calendar" moves={week}>
          <Tools week={week} />
        </TitleBar>
        <Later week={week} />
        <Week {...calendar} />
      </Swiped>
      <div className="p-scroller p-pane" role="region" aria-label="Details">
        <Notices week={week} />
        {week.pane ? <Pane week={week} /> : <Opened week={week} />}
        {!week.pane && !week.opened && week.query.data && (
          <p className="muted">Nothing this week.</p>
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

/** What a replan did, or what didn't fit, takes the day's place. */
function PhonePane({ week }: { week: WeekState }) {
  return (
    <div className="p-weekpane grid gap-4">
      <button type="button" className="small p-crumb" autoFocus onClick={week.close}>
        <Icon name="left" />
        This week
      </button>
      <Notices week={week} />
      <Pane week={week} />
    </div>
  );
}

function PhoneDay({ week }: { week: WeekState }) {
  const format = useFormat();
  const calendar = useCalendar(week);
  const at = `${week.day}T12:00:00`;
  const spare = week.planned.days.find(({ day }) => day === week.day)?.spare_minutes ?? null;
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
            {spare !== null && !week.stopped && `, ${spareOf(spare)}`}
          </p>
        </div>
        <Moves moves={week} step="Day" keys />
      </div>
      <div className="flex flex-wrap gap-2 empty:hidden">
        <Tools week={week} />
      </div>
      <Later week={week} />
      {week.pane === "nothing" && (
        <NothingLine planning={week.planned.planning} stopped={week.stopped} />
      )}
      <Day {...calendar} />
      {week.opened && (
        <Sheet week={week}>
          <Opened week={week} />
        </Sheet>
      )}
    </Swiped>
  );
}

function CalendarScreen({ search }: { search: WeekSearch }) {
  const week = useWeek(search);
  if (!week.phone) return <Computer week={week} />;
  const over = week.pane === PANES.plan || week.pane === PANES.left;
  return over ? <PhonePane week={week} /> : <PhoneDay week={week} />;
}

export function WeekScreen({ search }: { search: WeekSearch }) {
  return search.tab === "objectives" ? (
    <ObjectivesScreen search={search} />
  ) : (
    <CalendarScreen search={search} />
  );
}
