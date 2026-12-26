// A trip open beside the week (plan-week-1-panes.js, features §7): how you go, which you can change for this one trip,
// and where from and to. The places may be someone else's words: they are text.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { api, ApiError, type Schemas } from "@/api/client";
import { LinkButton } from "@/components/button";
import { Warning } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { PlaceName } from "@/routes/projects/place-name";
import { length } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import { settingsQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";
import type { Entry } from "./arrange";
import { type Trip, waysQuery } from "./data";
import { Facts, Head } from "./pane-parts";
import { whyRefused } from "./use-moving";
import { MODE, nameOf } from "./words";

type Way = Schemas["TripWay"];
type Mode = Schemas["TravelMode"];

const UNKNOWN: Partial<Record<NonNullable<Way["why"]>, string>> = {
  no_route: "No way there",
  no_timetable: "No timetable that far ahead",
  no_key: "Needs a Google Maps key",
  key_refused: "Google Maps refuses my key",
  no_answer: "Google Maps isn't answering",
};

/** "15 min, and 5 to park", "25 min, leaves 12:05". */
function lastsOf(format: Formatter, way: Way): string {
  if (way.minutes === null) return (way.why && UNKNOWN[way.why]) ?? "I don't know how long";
  const lasts = length(way.minutes);
  if (way.mode === "transit" && way.leaves_at)
    return `${lasts}, leaves ${format.time(way.leaves_at)}`;
  if (!way.buffer_minutes) return lasts;
  const what = way.mode === "taxi" ? "to be picked up" : "to park";
  return `${lasts}, and ${String(way.buffer_minutes)} ${what}`;
}

function useGoing(trip: Trip) {
  const write = useWrite();
  const queryClient = useQueryClient();
  // The one on its way: it shows as chosen at once
  const [asked, setAsked] = useState<Mode | null>(null);
  const [refused, setRefused] = useState("");
  /** null: by your rules again. */
  const go = async (mode: Mode | null) => {
    setRefused("");
    setAsked(mode);
    try {
      await write(
        (init) =>
          api.POST("/api/travel/{trip_id}/mode", {
            params: { path: { trip_id: trip.id } },
            body: { mode },
            ...init,
          }),
        () => (mode ? `This trip: ${MODE[mode].toLowerCase()}` : "This trip follows your rules"),
      );
      await queryClient.invalidateQueries({ queryKey: ["week-trips"] });
    } catch (error) {
      const over = error instanceof ApiError && error.code === "trip_over";
      setRefused(over ? "This trip is over, or what it was for has changed." : whyRefused(error));
    }
    setAsked(null);
  };
  return { mode: asked ?? trip.mode, busy: asked !== null, refused, go };
}

function How({ trip }: { trip: Trip }) {
  const format = useFormat();
  const { data: ways, isError } = useQuery(waysQuery(trip.id));
  const { mode, busy, refused, go } = useGoing(trip);
  return (
    <section className="p-section">
      <h3>How</h3>
      {refused && <Warning>{refused}</Warning>}
      {isError && !ways && <p className="muted">I can&apos;t tell the other ways just now.</p>}
      <div className="opts" role="group" aria-label="How" aria-busy={busy}>
        {ways?.map((way) => (
          <button
            key={way.mode}
            type="button"
            className="opt"
            aria-pressed={way.mode === mode}
            disabled={busy || (way.minutes === null && way.mode !== mode)}
            onClick={() => {
              if (way.mode !== mode) void go(way.mode);
            }}
          >
            <i />
            <span>
              {MODE[way.mode]}
              <br />
              <span className="small muted num">{lastsOf(format, way)}</span>
            </span>
          </button>
        ))}
      </div>
      {ways && (
        <p className="small muted">
          Times from Google Maps. By bike and on foot, a path may be missing.
        </p>
      )}
      {trip.asked_mode && (
        <span>
          <LinkButton disabled={busy} onClick={() => void go(null)}>
            Follow my rules again
          </LinkButton>
        </span>
      )}
    </section>
  );
}

/** What it is for: an event or a block of the week. */
const forOf = (trip: Trip, entries: Entry[]) =>
  entries.find((entry) => entry.id === (trip.event_id ?? trip.block_id));

export function TripPane({
  entry,
  entries,
  now,
}: {
  entry: Extract<Entry, { kind: "travel" }>;
  entries: Entry[];
  now: Date;
}) {
  const { trip } = entry;
  const { data: settings } = useQuery(settingsQuery);
  const home = settings?.home_place?.toLowerCase();
  const place = (address: string | null, googleId: string | null) => {
    if (!address || (!googleId && address.toLowerCase() === home)) return "Home";
    return <PlaceName googleId={googleId} words={address} />;
  };
  const what = forOf(trip, entries);
  const name = what && nameOf(what);
  // Once under way there is nothing to change
  const over = Date.parse(trip.at) <= now.getTime();
  return (
    <div className="p-main">
      <Head entry={entry} />
      {!trip.in_time && <Warning>You can&apos;t be there when it begins.</Warning>}
      {!over && <How trip={trip} />}
      <Facts
        facts={[
          ["For", name],
          ["From", place(trip.origin, trip.origin_place_id)],
          ["To", place(trip.destination, trip.destination_place_id)],
        ]}
      />
      <p className="small muted">
        In your main calendar as busy.{" "}
        {trip.yours
          ? "You changed it in Google, so it stays as you left it."
          : `It moves with ${name ? `"${name}"` : "what it is for"}.`}{" "}
        Which one I pick first is in{" "}
        <Link className="link" to="/settings/$page" params={{ page: "schedule-rules" }}>
          Schedule rules
        </Link>
        .
      </p>
    </div>
  );
}
