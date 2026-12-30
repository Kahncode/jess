// What Jess knows of a person beside the words of their page (jess-brain-2-forms.js, features §16c): when they can be
// reached, when you were last in touch, and their addresses. Someone with no page yet has these alone, at /people/<id>.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { type Person, peopleQuery, useYourZone } from "@/routes/people/data";
import { History } from "@/routes/people/history";
import { KeepInTouch } from "@/routes/people/keep-in-touch";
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

function LastContact({ person }: { person: Person }) {
  return (
    <section className="sec" aria-label="Last contact">
      <h2>Last contact</h2>
      <History id={person.id} name={person.name} />
      <KeepInTouch person={person} />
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

export function PersonParts({ person }: { person: Person }) {
  const yours = useYourZone();
  if (!yours) return null;
  return (
    <>
      <Hours person={person} yours={yours} />
      <LastContact person={person} />
      <Addresses person={person} />
    </>
  );
}

/** `path`: their page. */
export function PersonOfPage({ path }: { path: string }) {
  const { data: people, isError } = useQuery(peopleQuery);
  if (isError && !people)
    return (
      <p className="muted">I couldn&apos;t read when you spoke, and when they can be reached.</p>
    );
  const person = people?.find(({ page }) => page === path);
  return person && <PersonParts key={person.id} person={person} />;
}
