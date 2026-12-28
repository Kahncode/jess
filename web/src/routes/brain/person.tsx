// What a person's page has beside its words (jess-brain-2-forms.js, features §16c): when they can be reached, and where.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { type Person, peopleQuery, useYourZone } from "@/routes/people/data";
import { addressNote, hoursText, zoneText } from "@/routes/people/words";
import { usePeopleWrites, useSending } from "@/routes/people/writes";
import { useFormat } from "@/shell/format";
import { HoursForm } from "./hours-form";
import { saidOn } from "./words";

function Hours({ person, yours }: { person: Person; yours: string }) {
  const format = useFormat();
  const [editing, setEditing] = useState(false);
  // Closed again, the focus goes back to the button that opened it
  const [closed, setClosed] = useState(false);
  const { name, hours } = person;
  const title = `When ${name} can be reached`;
  const zone = hours && zoneText(hours.time_zone, yours);
  return (
    <section className="sec" aria-label={title}>
      <h2>{title}</h2>
      <p className="small muted">
        {hours
          ? `I plan calls and meetings with ${name} in these hours.`
          : `Give me their hours, and I plan calls and meetings with ${name} in them.`}
      </p>
      {editing ? (
        <HoursForm
          person={person}
          yours={yours}
          onClose={() => {
            setEditing(false);
            setClosed(true);
          }}
        />
      ) : (
        <Lines>
          <Line
            main={hours ? hoursText(format, hours) : "Any time"}
            note={
              hours &&
              [zone, saidOn(format, "You said so", person.hours_said_on)].filter(Boolean).join(". ")
            }
            end={
              <Button
                action="edit"
                small
                autoFocus={closed}
                aria-label={`Change when ${name} can be reached`}
                onClick={() => {
                  setEditing(true);
                }}
              >
                Change
              </Button>
            }
          />
        </Lines>
      )}
    </section>
  );
}

function Addresses({ person }: { person: Person }) {
  const format = useFormat();
  const writes = usePeopleWrites();
  const { busy, refused, send } = useSending();
  if (!person.addresses.length) return null;
  return (
    <section className="sec" aria-label="Addresses">
      <h2>Addresses</h2>
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        {person.addresses.map((each) => (
          <Line
            key={each.id}
            wrap
            main={
              <span className={each.claimed_by ? "sure claimed" : undefined}>{each.address}</span>
            }
            note={addressNote(format, each)}
            end={
              each.claimed_by && (
                <>
                  <Button
                    action="confirm"
                    small
                    disabled={busy}
                    aria-label={`Confirm: ${each.address}`}
                    onClick={() => void send(() => writes.confirmAddress(each.id))}
                  >
                    Confirm
                  </Button>
                  <Button
                    action="delete"
                    small
                    disabled={busy}
                    aria-label={`Delete: ${each.address}`}
                    onClick={() => void send(() => writes.removeAddress(each.id))}
                  >
                    Delete
                  </Button>
                </>
              )
            }
          />
        ))}
      </Lines>
    </section>
  );
}

/** `path`: their page. */
export function PersonParts({ path }: { path: string }) {
  const { data: people, isError } = useQuery(peopleQuery);
  const yours = useYourZone();
  if (isError && !people)
    return <p className="muted">I couldn&apos;t read when and where they can be reached.</p>;
  const person = people?.find(({ page }) => page === path);
  if (!person || !yours) return null;
  return (
    <>
      <Hours key={person.id} person={person} yours={yours} />
      <Addresses person={person} />
    </>
  );
}
