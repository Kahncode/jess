// A block open beside the week (plan-week.js): its task, why it is there, where else it fits, and moving it without
// dragging.

import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { ActionIcon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { shortWhen } from "@/routes/inbox/plan-words";
import { itemQuery } from "@/routes/projects/data";
import { FinishQuestion } from "@/routes/projects/page/finish-question";
import { KIND_WORD } from "@/routes/projects/page/more";
import { Field } from "@/routes/projects/page/panels";
import { useFinish } from "@/routes/projects/use-finish";
import { canHappenQuery } from "@/routes/projects/when/data";
import { length, takesWords } from "@/routes/projects/words";
import { useItemOnScreen } from "@/shell/chats-context";
import { useFormat } from "@/shell/format";
import { useShortcut } from "@/shell/shortcut-registry";
import type { Clash, Entry } from "./arrange";
import { whyHere } from "./block-words";
import { type Block, placeQuery } from "./data";
import { Facts, Head } from "./pane-parts";
import type { MovingBlocks } from "./use-moving";
import { nameOf } from "./words";

const minutesOf = (block: Block) =>
  block.starts_at && block.ends_at
    ? Math.round((Date.parse(block.ends_at) - Date.parse(block.starts_at)) / 60_000)
    : null;

interface ButtonsProps {
  block: Block;
  ready: boolean;
  quiet: boolean;
  onDone: () => void;
  onUnpin: () => void;
}

/** Done, Open page and Unpin; the first two by their keys too. Done waits for the task, which it needs. */
function BlockButtons({ block, ready, quiet, onDone, onUnpin }: ButtonsProps) {
  const navigate = useNavigate();
  useShortcut("done", onDone, ready && !block.done);
  useShortcut("open", () => {
    void navigate({ to: "/projects/$itemId", params: { itemId: block.item_id } });
  });
  return (
    <div className="flex flex-wrap gap-2">
      {!block.done && (
        <Button
          variant={quiet ? undefined : "primary"}
          action="confirm"
          disabled={!ready}
          onClick={onDone}
        >
          Done
        </Button>
      )}
      <Link className="btn" to="/projects/$itemId" params={{ itemId: block.item_id }}>
        <ActionIcon action="show" />
        Open page
      </Link>
      {block.pinned && !block.done && (
        <Button action="unpin" onClick={onUnpin}>
          Unpin
        </Button>
      )}
    </div>
  );
}

/** Its task couldn't be read, so Done is off: why, and another try. */
function TaskUnread({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="grid justify-items-start gap-2">
      <Warning>I can&apos;t read this task just now, so it can&apos;t be marked done here.</Warning>
      <Button action="run" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

/** A day and a time of your own. */
function AnotherTime({ block, onMove }: { block: Block; onMove: (starts: Date) => void }) {
  const format = useFormat();
  const minutes = Math.round(format.clock(block.starts_at ?? "") * 60);
  const two = (value: number) => String(value).padStart(2, "0");
  const [day, setDay] = useState(format.dayKey(block.starts_at ?? ""));
  const [time, setTime] = useState(`${two(Math.floor(minutes / 60))}:${two(minutes % 60)}`);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const [hour = 0, minute = 0] = time.split(":").map(Number);
    onMove(format.moment(day, hour * 60 + minute));
  };
  return (
    <form className="grid gap-3" aria-label="Another time" onSubmit={submit}>
      <div className="p-fields flex flex-wrap gap-2">
        <Field label="Day" type="date" short value={day} autoFocus onValue={setDay} />
        <Field label="Time" type="time" short value={time} onValue={setTime} />
      </div>
      <div>
        <Button type="submit" action="plan">
          Move it
        </Button>
      </div>
    </form>
  );
}

interface MoveToProps {
  block: Block;
  fits: { starts_at: string }[];
  phone: boolean;
  onMove: (starts: Date) => void;
}

function MoveTo({ block, fits, phone, onMove }: MoveToProps) {
  const format = useFormat();
  const [asking, setAsking] = useState(false);
  const move = (starts: Date) => {
    setAsking(false);
    onMove(starts);
  };
  return (
    <section className="p-section">
      <h3>Move it to</h3>
      <div className="flex flex-wrap gap-2">
        {fits.map(({ starts_at: at }) => (
          <Button
            key={at}
            small
            onClick={() => {
              move(new Date(at));
            }}
          >
            <span className="num">{shortWhen(format, at)}</span>
          </Button>
        ))}
        <Button
          small
          aria-expanded={asking}
          onClick={() => {
            setAsking(!asking);
          }}
        >
          Another time
        </Button>
      </div>
      {asking && <AnotherTime block={block} onMove={move} />}
      <p className="small muted">
        {phone ? "Or press it in the day, then drag." : "Or drag it in the week."} Nothing else
        moves until you replan.
      </p>
    </section>
  );
}

/** Why it is here. While that is read, or when it can't be, nothing is made up. */
function WhyHere({ block, due, now }: { block: Block; due: string | null; now: Date }) {
  const format = useFormat();
  const { data: place } = useQuery(placeQuery(block.id));
  const { data: hours } = useQuery(canHappenQuery(block.item_id, format.dayKey(now)));
  if (!place) return null;
  return (
    <section className="p-section">
      <h3>Why here</h3>
      <p>{whyHere(block, { place, due, hours }, format, now)}</p>
    </section>
  );
}

function Clashes({ clash: { block, events } }: { clash: Clash }) {
  const names = events.map((event) =>
    nameOf({ kind: "google", id: event.id, event, calendar: undefined }),
  );
  return (
    <p>
      At the same time as {[...new Set(names)].join(" and ")}.
      {block.pinned && " You put it here, so I leave it to you."}
    </p>
  );
}

export interface BlockPaneProps {
  entry: Extract<Entry, { kind: "jess" }>;
  clash: Clash | undefined;
  now: Date;
  /** Something above it asks for more: its own button isn't the main one. */
  quiet: boolean;
  phone: boolean;
  moving: MovingBlocks;
}

export function BlockPane({ entry, clash, now, quiet, phone, moving }: BlockPaneProps) {
  const { block } = entry;
  const { data: item, isError, refetch } = useQuery(itemQuery(block.item_id));
  const { data: place } = useQuery(placeQuery(block.id));
  const finish = useFinish();
  useItemOnScreen(block.item_id);
  const minutes = minutesOf(block);
  const whole = item && minutes === (item.planned_min ?? item.estimate_min);
  const { refused } = moving;
  return (
    <div className="p-main">
      <Head entry={entry} />
      {block.done && <p className="muted">Done.</p>}
      {refused?.block === block.id && <Warning>{refused.text}</Warning>}
      <BlockButtons
        block={block}
        ready={item !== undefined}
        quiet={quiet}
        onDone={() => {
          if (item) void finish.finish(item);
        }}
        onUnpin={() => void moving.unpin(block)}
      />
      {isError && !item && !block.done && <TaskUnread onRetry={() => void refetch()} />}
      {finish.asking && item && (
        <FinishQuestion open={finish.asking.open} word={KIND_WORD[item.preset]} finish={finish} />
      )}
      {finish.failed && <Warning>{finish.failed}</Warning>}
      {clash && <Clashes clash={clash} />}
      {!block.done && <WhyHere block={block} due={item?.due ?? null} now={now} />}
      {!block.done && block.starts_at && (
        <MoveTo
          block={block}
          fits={place?.fits ?? []}
          phone={phone}
          onMove={(starts) => void moving.move(block, starts)}
        />
      )}
      <Facts
        facts={[
          ["Project", item?.parent?.title],
          // Its length is the task's, unless the task is cut in several
          ["Takes", minutes === null ? null : whole ? takesWords(item) : length(minutes)],
        ]}
      />
    </div>
  );
}
