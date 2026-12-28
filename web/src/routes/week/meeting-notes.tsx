// What to know before a meeting, beside its event (plan-week.js, Notes for a meeting; features §14). Its lines may hold
// words of an email or an event, which may be anyone's: they are text, never markup, and a link opens only on https.

import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

import type { Schemas } from "@/api/client";
import { OutsideLink } from "@/components/outside-link";
import type { Formatter } from "@/lib/format";
import { spokenWhen } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

type Notes = Schemas["MeetingNotes"];
type Line = Schemas["NoteLine"];

/** Where a line comes from; nothing for the event itself, which is beside it. */
function Source({ source }: { source: Line["source"] }) {
  if (source.kind === "event") return null;
  if (source.kind === "item")
    return (
      <Link className="link" to="/projects/$itemId" params={{ itemId: source.item_id }}>
        {source.title}
      </Link>
    );
  const words = source.subject ? `Email "${source.subject}"` : "An email";
  return (
    <OutsideLink href={source.link} plain>
      {words}
    </OutsideLink>
  );
}

function Known({ title, lines }: { title: string; lines: readonly Line[] }) {
  if (!lines.length) return null;
  return (
    <section className="p-section">
      <h3>{title}</h3>
      {lines.map(({ text, source }, i) => (
        <p key={i} className="p-words">
          {text}
          {source.kind !== "event" && (
            <span className="small muted block">
              <Source source={source} />
            </span>
          )}
        </p>
      ))}
    </section>
  );
}

function lastWords(format: Formatter, last: Schemas["LastContact"] | null): string {
  if (!last) return "You've never met";
  const when = spokenWhen(format, last.at);
  return last.channel === "meeting" ? `Last met ${when}` : `Last email ${when}`;
}

function Who({ notes: { people, more_people } }: { notes: Notes }) {
  const format = useFormat();
  if (!people.length) return null;
  const nameOf = ({ name, address, person_id }: Schemas["NotePerson"]): ReactNode =>
    person_id === null ? (
      (name ?? address)
    ) : (
      <Link className="link" to="/people/$personId" params={{ personId: person_id }}>
        {name ?? address}
      </Link>
    );
  return (
    <section className="p-section">
      <h3>Who</h3>
      <dl className="p-facts">
        {people.map((person) => (
          <div key={person.address}>
            <dt>{nameOf(person)}</dt>
            <dd>{lastWords(format, person.last_contact)}</dd>
          </div>
        ))}
      </dl>
      {more_people > 0 && <p className="muted">And {more_people} more</p>}
    </section>
  );
}

export function MeetingNotes({ notes }: { notes: Notes }) {
  return (
    <>
      <Known title="Before you go in" lines={notes.about} />
      <Known title="Open between you" lines={notes.open} />
      <Who notes={notes} />
      <p className="small muted">
        Only you see this. It is here, not in Google, so the guests never get it.
      </p>
    </>
  );
}
