// The page of a task, project or goal (plan-item-2-page.js): one template for all. Its state and buttons, then its
// facts, notes, progress, tasks and log; a part with nothing in it is not drawn. Beside the list (`pane`), or whole
// (`full`): three columns on a computer, one on a phone.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Dot, Warning } from "@/components/surfaces";
import { spacesQuery } from "@/shell/queries";
import { type Detail, itemQuery } from "../data";
import { MenuButton } from "../menu";
import { OPEN } from "../search";
import type { Finish } from "../use-finish";
import { stateOf } from "../words";
import { Facts } from "./facts";
import { LogPart } from "./log";
import { FinishQuestion } from "./finish-question";
import { KIND_WORD, type More, moreEntries, useMore } from "./more";
import { Notes } from "./notes";
import { LabelsPanel, MovePanel, WaitPanel } from "./panels";
import { ProgressPart, TasksPart } from "./tasks";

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

function Head({ item, mode, onOpen, onBack }: { item: Detail } & Omit<PageProps, "id" | "finish">) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const state = stateOf(item);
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

function Actions({ item, more, finish }: { item: Detail; more: More; finish: Finish }) {
  const open = OPEN.includes(item.status);
  let main = null;
  if (item.preset === "task" && open)
    main = (
      <Button variant="primary" action="confirm" onClick={() => void finish.finish(item.id)}>
        Done
      </Button>
    );
  else if (item.preset === "project" && open)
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
        entries={moreEntries(item, more, finish)}
      />
    </div>
  );
}

function Opened({ item, more, finish }: { item: Detail; more: More; finish: Finish }) {
  const asking = finish.asking?.id === item.id ? finish.asking : null;
  return (
    <>
      {asking && (
        <FinishQuestion open={asking.open} word={KIND_WORD[item.preset]} finish={finish} />
      )}
      {more.panel === "wait" && <WaitPanel item={item} more={more} />}
      {more.panel === "labels" && <LabelsPanel item={item} more={more} />}
      {more.panel === "move" && <MovePanel item={item} more={more} />}
      {(more.failed ?? finish.failed) && <Warning>{more.failed ?? finish.failed}</Warning>}
    </>
  );
}

function Loaded({ item, mode, finish, onOpen, onBack }: { item: Detail } & Omit<PageProps, "id">) {
  const more = useMore();
  const top = (
    <>
      <Head item={item} mode={mode} onOpen={onOpen} onBack={onBack} />
      <Actions item={item} more={more} finish={finish} />
      <Opened item={item} more={more} finish={finish} />
    </>
  );
  const middle = (
    <>
      <Notes key={item.id} item={item} />
      <ProgressPart item={item} />
      <TasksPart
        item={item}
        adding={more.adding}
        finish={finish}
        onOpen={onOpen}
        onAdded={() => {
          more.setAdding(false);
        }}
      />
    </>
  );
  if (mode === "full")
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
          <Facts item={item} />
        </div>
      </div>
    );
  return (
    <div className="p-main">
      {top}
      <Facts item={item} />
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
