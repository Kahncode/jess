// What is open beside the week, or over it on a phone (plan-week.js): an event with its link to Google Calendar and
// what to know before a meeting, or a block with its task. An event's words may be anyone's: they are text, never markup (tech §1.3).

import { Button } from "@/components/button";
import { ActionIcon } from "@/components/icon";
import { Outside } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { AwayDetails, OffDetails } from "@/routes/trips/beside-week";
import { useHomeFormat } from "@/routes/trips/zones";
import { type Clash, daysOf, type Entry, timesOf } from "./arrange";
import { BlockPane } from "./block-pane";
import { MeetingNotes } from "./meeting-notes";
import { Facts, Head } from "./pane-parts";
import { TripPane } from "./trip-pane";
import type { MovingBlocks } from "./use-moving";
import { dayName, hoursOf, readAt, whenOf } from "./words";

type EventEntry = Extract<Entry, { kind: "google" }>;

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

/** Its time at home, when it is another there. */
function useAtHome(entry: EventEntry): string | null {
  const format = useFormat();
  const home = useHomeFormat();
  const [there, here] = [whenOf(entry, format), whenOf(entry, home)];
  if (timesOf(entry) === null || there === here) return null;
  const sameDay = daysOf(entry, format).first === daysOf(entry, home).first;
  return sameDay ? hoursOf(entry, home) : here;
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
      {event.notes && <MeetingNotes notes={event.notes} />}
      <Facts
        facts={[
          ["At home", useAtHome(entry)],
          ["Calendar", calendar?.name],
          ["Account", calendar?.account === calendar?.name ? null : calendar?.account],
          ["Where", event.place.trim()],
          ["Your answer", event.reply && ANSWERS[event.reply]],
          ["Shown as", event.busy ? null : "Free"],
        ]}
      />
      <Description entry={entry} />
      {event.busy && <p className="muted">I plan around it and never move it without your yes.</p>}
    </div>
  );
}

/** Where a block was before something came on it, and where it is now. */
function GhostDetails({
  entry,
  onOpen,
}: {
  entry: Extract<Entry, { kind: "ghost" }>;
  onOpen: (id: string) => void;
}) {
  const format = useFormat();
  const { ghost } = entry;
  const came = ghost.by.length ? `"${ghost.by.join('" and "')}" came` : "something came";
  return (
    <div className="p-main">
      <Head entry={entry} />
      <p className="muted">
        It was here until {came}. It is now on {dayName(format, format.dayKey(ghost.now))}{" "}
        {format.time(ghost.now)}.
      </p>
      <div>
        <Button
          action="show"
          onClick={() => {
            onOpen(ghost.block);
          }}
        >
          Show it
        </Button>
      </div>
    </div>
  );
}

export interface DetailsProps {
  entry: Entry;
  entries: Entry[];
  now: Date;
  clashes: Clash[];
  /** Something above it asks for more: its own button isn't the main one. */
  quiet: boolean;
  phone: boolean;
  moving: MovingBlocks;
  onOpen: (id: string) => void;
}

export function Details({ entry, entries, onOpen, clashes, ...shared }: DetailsProps) {
  if (entry.kind === "google") return <EventDetails entry={entry} now={shared.now} />;
  if (entry.kind === "away") return <AwayDetails entry={entry} />;
  if (entry.kind === "off") return <OffDetails entry={entry} />;
  if (entry.kind === "ghost") return <GhostDetails entry={entry} onOpen={onOpen} />;
  if (entry.kind === "travel")
    return <TripPane key={entry.id} entry={entry} entries={entries} now={shared.now} />;
  const clash = clashes.find(({ block }) => block.id === entry.id);
  return <BlockPane key={entry.id} entry={entry} clash={clash} {...shared} />;
}
