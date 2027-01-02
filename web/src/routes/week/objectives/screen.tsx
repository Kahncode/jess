// The Week's Objectives tab (features §7, plan-week-1-objectives.js): what you want done in the week shown, beside the one
// open. On a phone, the list, then its detail in its place.

import { useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Dot, Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { Moves, Swiped, Tabs, TitleBar } from "../parts";
import type { WeekSearch } from "../search";
import { readAt, weekName } from "../words";
import { AddObjective } from "./adding";
import { Carried } from "./carried";
import { ObjectiveList } from "./list";
import { ObjectivePane, PANE_ID } from "./pane";
import { type Objectives, useObjectives } from "./use-objectives";

/** Offline, or when Jess doesn't answer: what is shown is as it was, if it was read at all. */
function Unread({ week }: { week: Objectives }) {
  const format = useFormat();
  const { query, online, now } = week;
  if (online && !query.isError) return null;
  const since = query.data && readAt(format, new Date(query.dataUpdatedAt).toISOString(), now);
  return (
    <div className="p-notice" role="status">
      <Dot status="failed" />
      <p className="grow">
        <b>
          {online
            ? "I can't read your objectives just now."
            : "You're offline, so I can't read your objectives."}
        </b>
        {since && ` These are as of ${since}.`}
      </p>
      {online && (
        <span className="row">
          <Button action="run" onClick={() => void query.refetch()}>
            Try again
          </Button>
        </span>
      )}
    </div>
  );
}

function Empty({ week }: { week: Objectives }) {
  const format = useFormat();
  if (week.over)
    return (
      <div className="p-empty">
        <h2>No objectives that week</h2>
      </div>
    );
  const last = format.weekday(format.moment(week.week.at(-1) ?? week.first, 12 * 60));
  return (
    <div className="p-empty">
      <h2>No objectives yet</h2>
      <p className="muted">
        Pick what you want done by {last}. I plan it before the rest. It can be one task or a whole
        project.
      </p>
    </div>
  );
}

function Body({ week }: { week: Objectives }) {
  const list = useRef<HTMLDivElement>(null);
  if (!week.query.data) return null;
  return (
    <>
      {!week.over && <AddObjective week={week} />}
      {week.suggestions.length > 0 && (
        <Carried week={week} onSettled={() => list.current?.focus()} />
      )}
      <div ref={list} className="p-objectives" tabIndex={-1} role="group" aria-label="Objectives">
        {week.groups.length > 0 ? (
          <ObjectiveList week={week} />
        ) : (
          week.suggestions.length === 0 && <Empty week={week} />
        )}
      </div>
    </>
  );
}

function Computer({ week }: { week: Objectives }) {
  return (
    <div className="p-split timeline">
      <Swiped moves={week.moves} className="p-scroller">
        <TitleBar shown={week} tab="objectives" moves={week.moves} />
        <Unread week={week} />
        <Body key={week.first} week={week} />
      </Swiped>
      <div className="p-scroller p-pane" role="region" aria-label="Details">
        {week.opened && (
          <ObjectivePane key={week.opened.item.id} objective={week.opened} week={week} />
        )}
      </div>
    </div>
  );
}

/** What you open takes the focus, and gives it back to its row. */
function useFocus(opened: string | undefined) {
  useEffect(() => {
    if (opened === undefined) return;
    document.getElementById(PANE_ID)?.focus({ preventScroll: true });
    return () => {
      // Once the list is back
      setTimeout(() => {
        const row = document.querySelector(`[data-row="${CSS.escape(opened)}"]`);
        row?.querySelector<HTMLElement>(".p-name")?.focus();
      });
    };
  }, [opened]);
}

function Phone({ week }: { week: Objectives }) {
  const format = useFormat();
  const { opened, moves } = week;
  useFocus(opened?.item.id);
  if (opened)
    return (
      <div>
        <button type="button" className="small p-crumb" onClick={moves.close}>
          <Icon name="left" />
          Objectives
        </button>
        <Unread week={week} />
        <ObjectivePane key={opened.item.id} objective={opened} week={week} />
      </div>
    );
  return (
    <Swiped moves={moves} className="p-phone-day">
      <div className="p-titlebar">
        <h1 className="grow" aria-live="polite">
          {weekName(format, week.first, week.weekOfToday)}
        </h1>
        <Moves moves={moves} step="Week" />
      </div>
      <Tabs shown={week} tab="objectives" />
      <Unread week={week} />
      {week.finish.failed && <Warning>{week.finish.failed}</Warning>}
      <Body key={week.first} week={week} />
    </Swiped>
  );
}

export function ObjectivesScreen({ search }: { search: WeekSearch }) {
  const week = useObjectives(search);
  return week.phone ? <Phone week={week} /> : <Computer week={week} />;
}
