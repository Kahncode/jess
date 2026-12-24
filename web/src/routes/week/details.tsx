// What is open beside the week, or over it on a phone (plan-week.js): an event with its link to Google Calendar, or a
// block with its task. An event's words may be anyone's: they are text, never markup (tech §1.3).

import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { ActionIcon } from "@/components/icon";
import { Outside, Warning } from "@/components/surfaces";
import { itemQuery } from "@/routes/projects/data";
import { FinishQuestion } from "@/routes/projects/page/finish-question";
import { KIND_WORD } from "@/routes/projects/page/more";
import { useFinish } from "@/routes/projects/use-finish";
import { length } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import { useShortcut } from "@/shell/shortcut-registry";
import type { Clash, Entry } from "./arrange";
import type { Block } from "./data";
import { nameOf, readAt, whenOf } from "./words";

export const DETAILS_ID = "week-details";
type EventEntry = Extract<Entry, { kind: "google" }>;

function Head({ entry }: { entry: Entry }) {
  const format = useFormat();
  return (
    <div>
      <h2 className="p-panetitle" id={DETAILS_ID} tabIndex={-1}>
        {nameOf(entry)}
      </h2>
      <p className="muted num">{whenOf(entry, format)}</p>
    </div>
  );
}

function Facts({ facts }: { facts: [term: string, value: string | null | undefined][] }) {
  return (
    <dl className="p-facts">
      {facts.map(
        ([term, value]) =>
          value && (
            <div key={term}>
              <dt>{term}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}

const ANSWERS = {
  accepted: "Yes",
  tentative: "Maybe",
  waiting: "Not answered yet",
  declined: "No",
};

/** Its text as it was written, tags and all; another person's on sunken paper, with whose it is. */
function Description({ entry: { event } }: { entry: EventEntry }) {
  const text = event.description.trim();
  if (!text) return null;
  const words = <p className="p-words">{text}</p>;
  if (!event.untrusted) return words;
  return (
    <Outside source={event.author ? `Written by ${event.author}` : "From the event"}>
      {words}
    </Outside>
  );
}

function EventDetails({ entry, now }: { entry: EventEntry; now: Date }) {
  const format = useFormat();
  const { event, calendar } = entry;
  return (
    <div className="p-main">
      <Head entry={entry} />
      {event.link && (
        <div className="flex flex-wrap gap-2">
          <a className="btn" href={event.link} target="_blank" rel="noopener noreferrer">
            <ActionIcon action="open-elsewhere" />
            Open in Google
          </a>
        </div>
      )}
      {calendar?.problem && calendar.last_read_at && (
        <p className="muted">
          As last read at {readAt(format, calendar.last_read_at, now)}. It may have changed since.
        </p>
      )}
      <Facts
        facts={[
          ["Calendar", calendar?.name],
          ["Account", calendar?.account === calendar?.name ? null : calendar?.account],
          ["Where", event.place.trim()],
          ["Your answer", event.reply && ANSWERS[event.reply]],
          ["Shown as", event.busy ? null : "Free"],
        ]}
      />
      <Description entry={entry} />
    </div>
  );
}

const minutesOf = (block: Block) =>
  block.starts_at && block.ends_at
    ? Math.round((Date.parse(block.ends_at) - Date.parse(block.starts_at)) / 60_000)
    : null;

/** Done and Open page, by their buttons and their keys. Done waits for the task, which it needs. */
function BlockButtons({
  block,
  ready,
  quiet,
  onDone,
}: {
  block: Block;
  ready: boolean;
  quiet: boolean;
  onDone: () => void;
}) {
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

function BlockDetails({
  entry,
  clash,
  quiet,
}: {
  entry: Extract<Entry, { kind: "jess" }>;
  clash: Clash | undefined;
  quiet: boolean;
}) {
  const { block } = entry;
  const { data: item, isError, refetch } = useQuery(itemQuery(block.item_id));
  const finish = useFinish();
  const minutes = minutesOf(block);
  const names = clash?.events.map((event) =>
    nameOf({ kind: "google", id: event.id, event, calendar: undefined }),
  );
  return (
    <div className="p-main">
      <Head entry={entry} />
      {block.done && <p className="muted">Done.</p>}
      <BlockButtons
        block={block}
        ready={item !== undefined}
        quiet={quiet}
        onDone={() => {
          if (item) void finish.finish(item);
        }}
      />
      {isError && !item && !block.done && <TaskUnread onRetry={() => void refetch()} />}
      {finish.asking && item && (
        <FinishQuestion open={finish.asking.open} word={KIND_WORD[item.preset]} finish={finish} />
      )}
      {finish.failed && <Warning>{finish.failed}</Warning>}
      {names && <p>At the same time as {[...new Set(names)].join(" and ")}.</p>}
      <Facts
        facts={[
          ["Project", item?.parent?.title],
          ["Takes", minutes === null ? null : length(minutes)],
        ]}
      />
    </div>
  );
}

export interface DetailsProps {
  entry: Entry;
  now: Date;
  clashes: Clash[];
  /** Something above it asks for more: its own button isn't the main one. */
  quiet: boolean;
}

export function Details({ entry, now, clashes, quiet }: DetailsProps) {
  if (entry.kind === "google") return <EventDetails entry={entry} now={now} />;
  const clash = clashes.find(({ block }) => block.id === entry.id);
  return <BlockDetails key={entry.id} entry={entry} clash={clash} quiet={quiet} />;
}
