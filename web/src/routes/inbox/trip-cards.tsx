// The cards about trips (plan-time-off.js, "Lisbon trip"): what a trip found in your calendar would change, beside its
// question; the tasks that wait until you are home, with their ticks; and a device in another time zone without a trip.

import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { DecisionCard } from "@/components/decision";
import { Tick } from "@/components/tick";
import { Formatter } from "@/lib/format";
import { cityOf } from "@/lib/time-zones";
import { type Answering, useCardKeys } from "@/routes/inbox/answering";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf, type BesideOf, decideBy } from "@/routes/inbox/time-words";
import { TripPreview } from "@/routes/trips/preview";
import { TripRules } from "@/routes/trips/rules";
import { aheadOfHome } from "@/routes/trips/words";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";

/** Before your yes: nothing of it exists yet. */
function FoundTrip({ trip }: { trip: BesideOf<"trip"> }) {
  const ahead = aheadOfHome(trip);
  return (
    <>
      {ahead && <p className="muted">{ahead}</p>}
      <TripRules
        trip={trip}
        waits="Once you say yes, I ask which tasks can only be done at home."
        project={trip.project ? `${trip.project}, the one you have` : `A new one, ${trip.place}`}
      />
      <TripPreview trip={trip} mine={false} />
    </>
  );
}

function Elsewhere({ zones }: { zones: BesideOf<"device_zone"> }) {
  const format = useFormat();
  const now = useNow();
  const time = (zone: string) => new Formatter(format.locale, zone).time(now);
  const city = cityOf(zones.time_zone);
  return (
    <Part title="What each answer does">
      <Facts
        rows={[
          ["Now", `${time(zones.time_zone)} in ${city}, ${time(zones.home_zone)} at home`],
          ["While you're here", "Your hours, routines and reminders follow you until you're back"],
          ["You live here", `${city} becomes your home time zone`],
          ["Keep home time", "Nothing moves"],
        ]}
      />
    </Part>
  );
}

export function TripAside({ card }: { card: Card }) {
  const trip = besideOf(card, "trip");
  const zones = besideOf(card, "device_zone");
  if (!trip && !zones) return null;
  return (
    <aside className="inbox-aside">
      {trip && <FoundTrip trip={trip} />}
      {zones && <Elsewhere zones={zones} />}
    </aside>
  );
}

interface WaitsProps extends Answering {
  card: Card;
  beside: BesideOf<"trip_waits">;
  soon: boolean;
  onLater?: (() => void) | undefined;
}

/** The tasks that wait until you are home: what you untick is planned during the trip. */
export function WaitsCard({ card, beside, soon, onLater, ...on }: WaitsProps) {
  const { question: keys } = useCardKeys();
  const format = useFormat();
  const [left, setLeft] = useState<readonly string[]>([]);
  const { payload } = card;
  if (payload.template !== "confirm") return null;
  const { title, yes_label: yes, no_label: no } = payload;
  return (
    <DecisionCard
      question={title}
      why={
        <div className="grid gap-1">
          <p className="muted">They can&apos;t be done there. Untick what you can do there.</p>
          {beside.items.map(({ item_id: item, title: task, where }) => (
            <Tick
              key={item}
              text={`${task}, ${where}`}
              ticked={!left.includes(item)}
              onTick={(ticked) => {
                setLeft(ticked ? left.filter((each) => each !== item) : [...left, item]);
              }}
            />
          ))}
          <Link className="link small" to="/trips/$tripId" params={{ tripId: beside.trip_id }}>
            Open the trip
          </Link>
        </div>
      }
      decideBy={{ ...decideBy(card, soon, format), onLater }}
      answers={{
        kind: "confirm",
        buttons: [
          { id: "yes", label: yes, action: "confirm", shortcut: keys[0] },
          { id: "no", label: no, action: "close", shortcut: keys[1] },
        ],
      }}
      onAnswer={(id) => {
        const confirmed = id === "yes";
        const some = confirmed && left.length > 0;
        on.onAnswer(
          { template: "confirm", confirmed, ...(some && { left_out: [...left] }) },
          confirmed ? yes : no,
        );
      }}
      onDone={on.onDone}
    />
  );
}
