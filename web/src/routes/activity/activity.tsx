// Activity (features §9, jess-activity.js): what Jess did, newest first, beside the open entry. You and your other
// agents are one filter away, with the space chosen on this device, failures and search. On a phone the entry replaces the list.

import { useQuery } from "@tanstack/react-query";

import { Button, LinkButton } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { byDay, type Entry, type Who } from "@/routes/activity/data";
import { agentsQuery } from "@/routes/settings/agents-data";
import { EntryPane } from "@/routes/activity/entry";
import { type ActivitySearch, useActivity } from "@/routes/activity/use-activity";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { SpaceSwitcher } from "@/shell/space-switcher";
import { useAssistant } from "@/lib/theme";

interface RowProps {
  entry: Entry;
  /** The name of its space, if any. */
  space: string | undefined;
  on: boolean;
  onOpen: () => void;
}

function Row({ entry, space, on, onOpen }: RowProps) {
  const format = useFormat();
  const note = [entry.agent, space].filter(Boolean).join(" · ");
  return (
    <button
      type="button"
      className="list-row"
      data-entry={entry.id}
      aria-current={on ? "true" : undefined}
      onClick={onOpen}
    >
      <span>
        {entry.summary}
        {note && (
          <>
            <br />
            <span className="small muted">{note}</span>
          </>
        )}
      </span>
      <span className="small muted num">
        {entry.failure ? (
          <span className="row small">
            <span className="dot failed" />
            Failed
          </span>
        ) : (
          format.time(entry.created_at)
        )}
      </span>
    </button>
  );
}

/** The one agent whose entries are shown; pressed again, those of all. */
function OnlyAgent({ activity, id }: { activity: Activity; id: string }) {
  const { data: agents = [] } = useQuery(agentsQuery);
  // One removed since is named by what it did
  const name =
    agents.find((agent) => agent.id === id)?.name ?? activity.entries[0]?.agent ?? "One agent";
  return (
    <button
      type="button"
      className="pick inline-flex items-center gap-2"
      aria-pressed
      aria-label={`Only ${name}`}
      onClick={() => {
        activity.setWho("agents");
      }}
    >
      {name}
      <Icon name="close" />
    </button>
  );
}

function Nothing({ filtered, onClear }: { filtered: boolean; onClear: () => void }) {
  if (!filtered) return <p className="muted none">I haven&apos;t done anything today.</p>;
  return (
    <div className="none grid justify-items-start gap-2">
      <p className="muted">Nothing matches these filters.</p>
      <LinkButton onClick={onClear}>Clear filters</LinkButton>
    </div>
  );
}

type Activity = ReturnType<typeof useActivity>;

function FilterBar({ activity }: { activity: Activity }) {
  const { who, setWho, agent, failed, setFailed } = activity;
  const { name } = useAssistant();
  return (
    <div className="filters">
      <Segmented
        label="Who"
        segments={[
          { id: "jess", label: name },
          { id: "you", label: "You" },
          { id: "agents", label: "Your agents" },
        ]}
        value={who}
        onChange={(id) => {
          setWho(id as Who);
        }}
      />
      {agent && <OnlyAgent activity={activity} id={agent} />}
      <SpaceSwitcher />
      <button
        type="button"
        className="pick"
        aria-pressed={failed}
        onClick={() => {
          setFailed(!failed);
        }}
      >
        Only failures
      </button>
    </div>
  );
}

function Days({ activity, now }: { activity: Activity; now: Date }) {
  const format = useFormat();
  const { data: spaces } = useQuery(spacesQuery);
  return byDay(activity.entries, format, now).map((day) => (
    <div className="day" key={day.label}>
      <span className="label">{day.label}</span>
      {day.entries.map((entry) => (
        <Row
          key={entry.id}
          entry={entry}
          space={spaces?.find((s) => s.id === entry.space_id)?.name}
          on={entry === activity.shown}
          onOpen={() => {
            activity.show(entry);
          }}
        />
      ))}
    </div>
  ));
}

function Search({ search, setSearch }: Activity) {
  return (
    <span className="field search">
      <Icon name="search" />
      <input
        type="search"
        aria-label="Search activity"
        placeholder="Search"
        value={search}
        onChange={(event) => {
          setSearch(event.target.value);
        }}
      />
    </span>
  );
}

export function ActivityScreen(search: ActivitySearch) {
  const activity = useActivity(search);
  const { query, entries, shown } = activity;
  const now = new Date();
  return (
    <div className="screen">
      <div className="screen-top">
        <h1 className="grow">Activity</h1>
        <Search {...activity} />
      </div>
      <div className="panes" data-open={activity.opened ? "entry" : "list"}>
        <div className="pane-list">
          <FilterBar activity={activity} />
          <Days activity={activity} now={now} />
          {query.data && !entries.length && (
            <Nothing filtered={activity.filtered} onClear={activity.clear} />
          )}
          {query.hasNextPage && (
            <Button action="show" small onClick={() => void query.fetchNextPage()}>
              Show older
            </Button>
          )}
        </div>
        <div className="pane">
          <button
            type="button"
            className="link back"
            onClick={() => {
              activity.show(null);
            }}
          >
            <Icon name="left" />
            Activity
          </button>
          {shown && <EntryPane key={shown.id} entry={shown} now={now} />}
        </div>
      </div>
    </div>
  );
}
