// Projects on a timeline (plan-timeline.js): the chart beside the item open and what has no time yet; on a phone, each
// project's items in their order. It only shows: a time changes in the Week, a link on the item's page (D220).

import { useMemo, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { Dot } from "@/components/surfaces";
import { Timeline, TimelineLegend } from "@/components/timeline";
import { usePhone } from "@/lib/phone";
import { AskedFor } from "@/routes/views/asked";
import { ViewBar } from "@/routes/views/bar";
import { isSet } from "@/routes/views/filter";
import { useItemOnScreen } from "@/shell/chats-context";
import { useFormat } from "@/shell/format";
import { ItemPage } from "../page/page";
import { useFinish } from "../use-finish";
import { ViewSwitch } from "../view-switch";
import { chartOf } from "./layout";
import { Steps, Unplanned } from "./lists";
import { type Scale, SCALES, type TimelineSearch } from "./search";
import { type ShownTimeline, useTimeline } from "./use-timeline";
import { roomOf } from "./words";

interface Props {
  timeline: ShownTimeline;
  search: TimelineSearch;
}

/** The name of the view open, and what you asked for. */
function Title({ timeline: { view } }: { timeline: ShownTimeline }) {
  return (
    <div className="min-w-0 flex-1">
      <h1>{view.kept?.name ?? view.called ?? "Projects"}</h1>
      <AskedFor view={view} />
    </div>
  );
}

/** Why there is nothing to draw, if there isn't. */
function Nothing({ timeline }: { timeline: ShownTimeline }) {
  const { query, found } = timeline;
  if (query.isError)
    return (
      <div className="p-notice" role="status">
        <Dot status="failed" />
        <p>
          <b>I can't read your projects just now.</b>
        </p>
        <span className="row">
          <Button action="run" onClick={() => void query.refetch()}>
            Try again
          </Button>
        </span>
      </div>
    );
  if (!found || found.groups.length) return null;
  const narrowed = isSet(timeline.view.filter);
  const none = narrowed ? "Nothing matches these filters" : "No projects yet";
  return (
    <div className="p-empty">
      <h2>{found.unplanned.length ? "Nothing has a time yet" : none}</h2>
    </div>
  );
}

function Chart({ timeline, search }: Props) {
  const format = useFormat();
  const { found, now, shown, open } = timeline;
  const scale = search.scale ?? "5w";
  const chart = useMemo(
    () => (found?.groups.length ? chartOf(format, found, scale, now) : null),
    [found, format, scale, now],
  );
  if (!chart) return null;
  return (
    <>
      <Timeline {...chart} current={shown} onOpen={open} />
      <TimelineLegend />
    </>
  );
}

/** The room the open item has, when that is nearly none. */
function Alert({ timeline }: { timeline: ShownTimeline }) {
  const format = useFormat();
  const item = timeline.found?.order.find((each) => each.id === timeline.shown);
  const room = item && roomOf(format, item, timeline.now);
  if (!room?.tight) return null;
  return (
    <div className="small flex items-center gap-2">
      <Dot status="soon" />
      <span>
        {room.words}
        {room.why}
      </span>
    </div>
  );
}

function Opened({ timeline }: { timeline: ShownTimeline }) {
  const finish = useFinish();
  const { shown } = timeline;
  if (!shown) return null;
  return (
    <>
      <Alert timeline={timeline} />
      <ItemPage
        id={shown}
        mode="pane"
        finish={finish}
        onOpen={(id) => {
          timeline.open(id);
        }}
        onBack={timeline.close}
      />
    </>
  );
}

function Pane({ timeline }: { timeline: ShownTimeline }) {
  const [listed, setListed] = useState(false);
  const { found } = timeline;
  const unplanned = found?.unplanned ?? [];
  return (
    <div className="p-scroller p-pane" role="region" aria-label="Details">
      <div className="p-tabs">
        {[false, true].map((list) => (
          <button
            key={String(list)}
            type="button"
            aria-pressed={listed === list}
            onClick={() => {
              setListed(list);
            }}
          >
            {list ? `No time yet, ${String(unplanned.length)}` : "Opened"}
          </button>
        ))}
      </div>
      {listed && found ? (
        <Unplanned
          found={found}
          now={timeline.now}
          onOpen={(id) => {
            timeline.open(id);
            setListed(false);
          }}
        />
      ) : (
        <Opened timeline={timeline} />
      )}
    </div>
  );
}

function Computer({ timeline, search }: Props) {
  return (
    <div className="p-split timeline">
      <div className="p-scroller">
        <div className="p-titlebar">
          <Title timeline={timeline} />
          <Segmented
            label="Time shown"
            segments={[...SCALES]}
            value={search.scale ?? "5w"}
            onChange={(id) => {
              const scale = id as Scale;
              timeline.rescale(scale === "5w" ? undefined : scale);
            }}
          />
          <ViewSwitch view="timeline" search={timeline.address} />
        </div>
        <ViewBar view={timeline.view} items={timeline.items} />
        <Nothing timeline={timeline} />
        <Chart timeline={timeline} search={search} />
      </div>
      <Pane timeline={timeline} />
    </div>
  );
}

function Phone({ timeline, search }: Props) {
  const [listed, setListed] = useState(false);
  const { found, now } = timeline;
  if (search.open)
    return (
      <div className="p-timephone">
        <button type="button" className="small p-crumb" onClick={timeline.close}>
          <Icon name="left" />
          Projects
        </button>
        <Opened timeline={timeline} />
      </div>
    );
  return (
    <div className="p-timephone">
      <div className="p-titlebar">
        <Title timeline={timeline} />
        <ViewSwitch view="timeline" search={timeline.address} />
      </div>
      <ViewBar view={timeline.view} items={timeline.items}>
        {found && found.unplanned.length > 0 && (
          <button
            type="button"
            className={listed ? "btn sm p-on" : "btn sm"}
            aria-expanded={listed}
            onClick={() => {
              setListed(!listed);
            }}
          >
            No time yet, {found.unplanned.length}
          </button>
        )}
      </ViewBar>
      {listed && found && <Unplanned found={found} now={now} onOpen={timeline.open} />}
      <Nothing timeline={timeline} />
      {found && <Steps found={found} now={now} onOpen={timeline.open} />}
    </div>
  );
}

export function TimelineScreen({ search }: { search: TimelineSearch }) {
  const timeline = useTimeline(search);
  const phone = usePhone();
  useItemOnScreen(phone ? search.open : timeline.shown);
  const Shown = phone ? Phone : Computer;
  return <Shown timeline={timeline} search={search} />;
}
