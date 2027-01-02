// The page of a task, project or goal (plan-item-2-page.js): one template for all. Its state and buttons, then its
// facts, notes, progress, tasks and log; a part with nothing in it is not drawn. Beside the list (`pane`), or whole
// (`full`): three columns on a computer, one on a phone.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Dot, type Status, Warning } from "@/components/surfaces";
import { usePhone } from "@/lib/phone";
import { TripPart } from "@/routes/trips/in-project";
import { useThisWeek } from "@/routes/week/objectives/this-week";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { type Detail, isGoal, itemQuery } from "../data";
import { useGoal } from "../goals/data";
import { GoalProgress } from "../goals/progress";
import { ServingPart } from "../goals/serving";
import { standing } from "../goals/words";
import { MenuButton } from "../menu";
import { repeatState } from "../repeats";
import { OPEN } from "../statuses";
import type { Finish } from "../use-finish";
import { stateOf } from "../words";
import { AtWork } from "./at-work";
import { BlockedPart } from "./blocked";
import { CostPart } from "./cost";
import { Facts } from "./facts";
import { LeftAlone } from "./left-alone";
import { LogPart } from "./log";
import { FinishQuestion } from "./finish-question";
import { JessPart, MadePart } from "./jess-part";
import { KIND_WORD, type More, moreEntries, useMore } from "./more";
import { NoTime } from "./no-time";
import { Notes } from "./notes";
import { LabelsPanel, MovePanel, WaitPanel } from "./panels";
import { PeoplePanel } from "./people-panel";
import { PlacePanel } from "./place-panel";
import { RemindPanel } from "./remind-panel";
import { RepeatPanel } from "./repeat-panel";
import { MoveOnePanel, TimesPart } from "./times";
import { SourcesPart } from "./sources-part";
import { type Split, useSplit } from "./split";
import { ProgressPart, TasksPart } from "./tasks";
import { WhenPanel } from "./when-panel";

export type PageMode = "pane" | "full";

export interface PageProps {
  id: string;
  mode: PageMode;
  finish: Finish;
  /** Open another item: in the pane, or as its page. */
  onOpen: (id: string) => void;
  /** Back to the list, on a phone or from the whole page. */
  onBack: () => void;
}

/** Its state, with its dot: while it is open, a goal's from its number and a repeating one's from its current time. */
function useItemState(item: Detail): { dot: Status; words: string } {
  const format = useFormat();
  const goal = useGoal(item);
  const repeating = ["not_started", "planned", "in_progress"].includes(item.status);
  if (goal && repeating) return standing(format, goal);
  const found = repeating ? repeatState(format, item) : null;
  if (found) return { dot: found.late ? "soon" : "idle", words: found.words };
  return stateOf(item);
}

function Head({ item, mode, onOpen, onBack }: { item: Detail } & Omit<PageProps, "id" | "finish">) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const state = useItemState(item);
  const parent = item.parent;
  const where = spaces.find((s) => s.id === item.space_id)?.name;
  return (
    <div className="p-itemhead">
      <div className="flex items-center gap-2">
        {parent ? (
          <button
            type="button"
            className="small p-crumb"
            onClick={() => {
              onOpen(parent.id);
            }}
          >
            <Icon name="left" />
            {parent.title}
          </button>
        ) : mode === "full" ? (
          <button type="button" className="small p-crumb" onClick={onBack}>
            <Icon name="left" />
            Projects
          </button>
        ) : (
          <span className="small p-crumb">{where}</span>
        )}
        {mode === "pane" && (
          <>
            <span className="grow" />
            <Link className="small p-open" to="/projects/$itemId" params={{ itemId: item.id }}>
              Open page
            </Link>
          </>
        )}
      </div>
      {mode === "pane" ? <h2 className="p-panetitle">{item.title}</h2> : <h1>{item.title}</h1>}
      <div className="small">
        <span className="p-dot">
          <Dot status={state.dot} />
          {state.words}
        </span>
      </div>
    </div>
  );
}

interface OpenedProps {
  item: Detail;
  more: More;
  finish: Finish;
  split: Split;
}

function Actions({ item, more, finish, split }: OpenedProps) {
  const open = OPEN.includes(item.status);
  const week = useThisWeek(item);
  let main = null;
  if (item.preset === "task" && open)
    main = (
      <Button variant="primary" action="confirm" onClick={() => void finish.finish(item)}>
        Done
      </Button>
    );
  else if ((item.preset === "project" || isGoal(item)) && open)
    main = (
      <Button
        action="add"
        onClick={() => {
          more.setAdding(true);
        }}
      >
        Add a task
      </Button>
    );
  return (
    <div className="flex flex-wrap items-center gap-2">
      {main}
      <MenuButton
        label="More"
        ariaLabel="More"
        className="btn p-square"
        content={<Icon name="more" />}
        entries={moreEntries(item, more, finish, week, split)}
      />
    </div>
  );
}

function Opened({ item, more, finish, split }: OpenedProps) {
  const failed = more.failed ?? finish.failed ?? split.failed;
  const asking = finish.asking?.id === item.id ? finish.asking : null;
  return (
    <>
      {asking && (
        <FinishQuestion open={asking.open} word={KIND_WORD[item.preset]} finish={finish} />
      )}
      {more.panel === "wait" && <WaitPanel item={item} more={more} />}
      {more.panel === "repeat" && <RepeatPanel item={item} more={more} />}
      {more.panel === "remind" && <RemindPanel item={item} more={more} />}
      {more.panel === "place" && <PlacePanel item={item} more={more} />}
      {more.panel === "can-happen" && <WhenPanel item={item} more={more} />}
      {more.panel === "people" && <PeoplePanel item={item} more={more} />}
      <NoTime item={item} more={more} />
      {more.panel === "move-one" && more.moving && (
        <MoveOnePanel key={more.moving.id} item={item} occurrence={more.moving} more={more} />
      )}
      {more.panel === "labels" && <LabelsPanel item={item} more={more} />}
      {more.panel === "move" && <MovePanel item={item} more={more} />}
      {split.busy && (
        <p className="small muted" role="status">
          Splitting it…
        </p>
      )}
      {failed && <Warning>{failed}</Warning>}
    </>
  );
}

/** Its times, what Jess made, its notes, progress, what is under it and what blocks it. */
function Middle(props: {
  item: Detail;
  more: More;
  finish: Finish;
  narrow: boolean;
  onOpen: (id: string) => void;
}) {
  const { item, more, finish, narrow, onOpen } = props;
  return (
    <>
      <TimesPart item={item} more={more} />
      <MadePart item={item} />
      <Notes key={item.id} item={item} />
      {isGoal(item) ? (
        <GoalProgress
          item={item}
          narrow={narrow}
          onMeasure={() => {
            more.setPanel("measure");
          }}
        />
      ) : (
        <ProgressPart item={item} />
      )}
      <TasksPart
        item={item}
        adding={more.adding}
        finish={finish}
        onOpen={onOpen}
        onAdded={() => {
          more.setAdding(false);
        }}
      />
      {isGoal(item) && <ServingPart item={item} onOpen={onOpen} />}
      <BlockedPart item={item} more={more} />
    </>
  );
}

function Loaded({ item, mode, finish, onOpen, onBack }: { item: Detail } & Omit<PageProps, "id">) {
  const more = useMore();
  const split = useSplit();
  const phone = usePhone();
  const top = (
    <>
      <Head item={item} mode={mode} onOpen={onOpen} onBack={onBack} />
      <Actions item={item} more={more} finish={finish} split={split} />
      <AtWork item={item} />
      <LeftAlone item={item} more={more} />
      <Opened item={item} more={more} finish={finish} split={split} />
    </>
  );
  const columns = mode === "full" && !phone;
  const middle = (
    <Middle item={item} more={more} finish={finish} narrow={!columns} onOpen={onOpen} />
  );
  // On a phone, one column: what Jess does on it comes before the rest, as beside the list
  if (columns)
    return (
      <div className="p-full">
        <div className="p-scroller p-main">
          {top}
          {middle}
        </div>
        <div className="p-scroller">
          <LogPart item={item} />
        </div>
        <div className="p-scroller">
          <JessPart item={item} />
          <TripPart project={item.id} />
          <Facts item={item} more={more} />
          <SourcesPart item={item} />
          <CostPart item={item} />
        </div>
      </div>
    );
  return (
    <div className="p-main">
      {top}
      <JessPart item={item} />
      <TripPart project={item.id} />
      <Facts item={item} more={more} />
      <SourcesPart item={item} />
      <CostPart item={item} />
      {middle}
      <LogPart item={item} />
    </div>
  );
}

export function ItemPage({ id, ...props }: PageProps) {
  const { data: item, isError } = useQuery(itemQuery(id));
  if (isError)
    return <p className="muted">I can&apos;t find this item. It may have been dropped.</p>;
  if (!item) return null;
  return <Loaded key={item.id} item={item} {...props} />;
}
