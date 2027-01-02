// On the page of the project a trip is kept under: its dates, its place and where you stay, changed there.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { type Away, awayQuery } from "./data";
import { TripForm } from "./form";
import { tripDays } from "./words";
import { useHomeFormat } from "./zones";

function OfTrip({ trip }: { trip: Away }) {
  const home = useHomeFormat();
  const [editing, setEditing] = useState(false);
  const facts = [
    ["Dates", tripDays(home, trip)],
    ["Place", trip.place],
    ["Where you stay", trip.base_address ?? "Not known yet"],
  ];
  return (
    <section className="p-section" aria-label="The trip">
      <div className="flex items-center gap-2">
        <h2 className="grow">The trip</h2>
        {!editing && (
          <Button
            action="edit"
            small
            aria-label="Edit the trip"
            onClick={() => {
              setEditing(true);
            }}
          >
            Edit
          </Button>
        )}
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
          <dl className="p-facts">
            {facts.map(([name, value]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <Link className="link small" to="/trips/$tripId" params={{ tripId: trip.id }}>
            Open the trip
          </Link>
        </>
      )}
    </section>
  );
}

export function TripPart({ project }: { project: string }) {
  const { data } = useQuery(awayQuery);
  const trips = data?.trips.filter((trip) => trip.project_id === project) ?? [];
  return trips.map((trip) => <OfTrip key={trip.id} trip={trip} />);
}
