// The page of a trip, /trips/<id> (plan-time-off.js, "Lisbon trip"): what it changes, changed here, beside three of its
// days in its time.

import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { Tick } from "@/components/tick";
import { useFormat } from "@/shell/format";
import { type TripPage, tripQuery, useTripWrites } from "./data";
import { TripForm } from "./form";
import { TripPreview } from "./preview";
import { TripRules } from "./rules";
import { aheadOfHome, tripDays, tripName } from "./words";
import { useHomeFormat } from "./zones";

/** The tasks that wait until you are home: unticked, one is planned there. */
function Waits({ trip }: { trip: TripPage }) {
  const { setWait } = useTripWrites(trip.id);
  // As you said it, until the page has it
  const [said, setSaid] = useState<Readonly<Record<string, boolean>>>({});
  const [failed, setFailed] = useState(false);
  if (!trip.waits.length) return "Nothing so far. I look at your tasks in the four weeks before.";
  const say = async (item: string, waits: boolean) => {
    setSaid((now) => ({ ...now, [item]: waits }));
    setFailed(false);
    await setWait(item, waits).catch(() => {
      setFailed(true);
    });
    setSaid((now) => Object.fromEntries(Object.entries(now).filter(([each]) => each !== item)));
  };
  return (
    <>
      {trip.waits.map(({ item_id: item, title, waits }) => (
        <Tick
          key={item}
          text={title}
          ticked={said[item] ?? waits}
          onTick={(ticked) => void say(item, ticked)}
        />
      ))}
      <p className="small muted">Untick what you can do there.</p>
      {failed && <Warning>I couldn&apos;t save that. Try again.</Warning>}
    </>
  );
}

function Loaded({ trip }: { trip: TripPage }) {
  const navigate = useNavigate();
  const format = useFormat();
  const home = useHomeFormat();
  const { remove } = useTripWrites(trip.id);
  const [editing, setEditing] = useState(false);
  const [failed, setFailed] = useState(false);
  const day = format.dayKey(trip.starts_at);
  return (
    <div className="p-split away">
      <div className="p-scroller p-main">
        <div>
          <Link className="small p-crumb" to="/week" search={{ day }}>
            <Icon name="left" />
            Week
          </Link>
          <h1>{tripName(trip)}</h1>
          <p className="muted">
            {[`${tripDays(home, trip)}.`, aheadOfHome(trip)].filter(Boolean).join(" ")}
          </p>
        </div>
        {editing ? (
          <TripForm
            trip={trip}
            onDone={() => {
              setEditing(false);
            }}
          />
        ) : (
          <>
            <TripRules
              trip={trip}
              homeTime={trip.home_time}
              waits={<Waits trip={trip} />}
              project={
                <Link className="link" to="/projects/$itemId" params={{ itemId: trip.project_id }}>
                  {trip.project}
                </Link>
              }
            />
            {failed && <Warning>I couldn&apos;t remove it. Try again.</Warning>}
            <div className="flex flex-wrap gap-2">
              <Button
                action="edit"
                onClick={() => {
                  setEditing(true);
                }}
              >
                Change it
              </Button>
              <Button
                action="delete"
                onClick={() => {
                  remove().then(
                    () => void navigate({ to: "/week", search: { day } }),
                    () => {
                      setFailed(true);
                    },
                  );
                }}
              >
                Remove the trip
              </Button>
            </div>
          </>
        )}
      </div>
      <div className="p-scroller">
        <TripPreview trip={trip} mine homeTime={trip.home_time} />
      </div>
    </div>
  );
}

export function TripScreen({ id }: { id: string }) {
  const { data: trip, isError } = useQuery(tripQuery(id));
  if (isError)
    return <p className="muted">I can&apos;t find this trip. It may have been removed.</p>;
  return trip ? <Loaded trip={trip} /> : null;
}
