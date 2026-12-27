// The day's mail (daily-1-mail.js): each email in one of two groups, with what it called for and the button that says
// otherwise. And the emails of strangers that seem to give Jess orders, together, each to read anyway on its own.

import { useState } from "react";

import type { Schemas } from "@/api/client";
import { Button, LinkButton } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { type Answering, useCardKeys } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";
import { TextCard } from "@/routes/inbox/mail-cards";
import { type SortedWrites, useSortedWrites } from "@/routes/inbox/mail-data";
import { callsWords, otherWord, saidWord, whoOf } from "@/routes/inbox/mail-words";
import { besideOf } from "@/routes/inbox/time-words";

type One = { card: Card } & Answering;
type Email = Schemas["DayEmail"];

// How many of a group are shown before Show more; one more is shown as itself
const SHOWN = 3;

interface RowProps {
  email: Pick<Email, "id" | "sender" | "sender_name" | "subject">;
  /** What came of it. */
  did: string;
  /** What Jess has of it now. */
  matters: boolean;
  writes: SortedWrites;
}

/** The button that says the other thing of an email, by its name for a screen reader. */
export function Correct({ email, matters, writes }: Omit<RowProps, "did">) {
  const other = otherWord(matters);
  return (
    <Button
      small
      aria-label={`${other}: ${whoOf(email)}, ${email.subject}`}
      onClick={() => void writes.correct(email.id, !matters)}
    >
      {other}
    </Button>
  );
}

function Row({ email, did, matters, writes }: RowProps) {
  return (
    <Line
      wrap
      main={<span className="wrap-anywhere">{whoOf(email)}</span>}
      note={
        <span className="wrap-anywhere">
          {email.subject || "No subject"} · {did}
        </span>
      }
      end={<Correct email={email} matters={matters} writes={writes} />}
    />
  );
}

export function MailDay({ card, ...on }: One) {
  const { question: keys } = useCardKeys();
  const writes = useSortedWrites();
  const [all, setAll] = useState(false);
  const beside = besideOf(card, "mail_day");
  // Each stays where it was when the card opened: a correction never moves a row under your finger
  const [needed] = useState(() => new Set(beside?.needs_you.map(({ id }) => id)));
  const { payload } = card;
  if (payload.template !== "choose" || !beside) return null;
  const emails = [...beside.needs_you, ...beside.rest];
  const sorted = new Set(beside.needs_you.map(({ id }) => id));
  const groups = [
    { label: "Needs you", emails: emails.filter(({ id }) => needed.has(id)) },
    { label: "Needs nothing", emails: emails.filter(({ id }) => !needed.has(id)) },
  ].filter((group) => group.emails.length > 0);
  const shownOf = (group: Email[]) =>
    all || group.length <= SHOWN + 1 ? group : group.slice(0, SHOWN);
  const hidden = groups.reduce(
    (sum, group) => sum + group.emails.length - shownOf(group.emails).length,
    0,
  );
  const row = (email: Email) => {
    const kept = email.corrected ?? sorted.has(email.id);
    const matters = writes.said[email.id] ?? kept;
    const corrected = email.id in writes.said || email.corrected !== null;
    const did = corrected ? saidWord(matters) : callsWords(email.calls_for, matters);
    return <Row key={email.id} email={email} did={did} matters={matters} writes={writes} />;
  };
  const label = (id: string) => payload.options.find(({ key }) => key === id)?.label ?? id;
  return (
    <TextCard
      title={payload.title}
      line={`${String(emails.length)} ${emails.length === 1 ? "email" : "emails"}. Correct what I got wrong and I learn from it.`}
      warning={null}
      answers={payload.options.map(({ key, label: words }, i) => ({
        id: key,
        label: words,
        action: key === "stop" ? "close" : "confirm",
        primary: key !== "stop",
        shortcut: keys[i],
      }))}
      onAnswer={(id) => {
        on.onAnswer({ template: "choose", option: id }, label(id));
      }}
      onDone={on.onDone}
    >
      {groups.map((group) => (
        <div key={group.label} role="group" aria-label={group.label}>
          <div className="label">{group.label}</div>
          <Lines>{shownOf(group.emails).map(row)}</Lines>
        </div>
      ))}
      {hidden > 0 && (
        <div>
          <LinkButton
            onClick={() => {
              setAll(true);
            }}
          >
            Show {hidden} more
          </LinkButton>
        </div>
      )}
    </TextCard>
  );
}

type Passage = Schemas["StrangersPassage"];

function Order({ found, writes }: { found: Passage; writes: SortedWrites }) {
  const { id, who, name } = found.found_in;
  const from = [who ?? "No sender", name ? `"${name}"` : "No subject"].join(" · ");
  const read = found.read === true || Boolean(id && writes.said[id]);
  return (
    <figure className="card outside m-0">
      <figcaption className="small muted wrap-anywhere">{from}</figcaption>
      <blockquote className="passage">{found.passage}</blockquote>
      {read ? (
        <p className="small muted">I read it with your next mail, as someone else&apos;s words.</p>
      ) : (
        id && (
          <div>
            <Button
              small
              action="show"
              aria-label={`Read it anyway: ${from}`}
              onClick={() => void writes.readAnyway(id)}
            >
              Read it anyway
            </Button>
          </div>
        )
      )}
    </figure>
  );
}

/** Orders from strangers: each passage as text, then one button for all of them. */
export function Strangers({ card, ...on }: One) {
  const { question: keys } = useCardKeys();
  const writes = useSortedWrites();
  const beside = besideOf(card, "injections");
  const { payload } = card;
  const ignore =
    payload.template === "choose" ? payload.options.find(({ key }) => key === "ignore") : undefined;
  if (payload.template !== "choose" || !beside || !ignore) return null;
  return (
    <TextCard
      title={payload.title}
      line={payload.line ?? ""}
      warning={null}
      answers={[{ id: ignore.key, label: ignore.label, action: "close", shortcut: keys[0] }]}
      onAnswer={() => {
        on.onAnswer({ template: "choose", option: ignore.key }, ignore.label);
      }}
      onDone={on.onDone}
    >
      {beside.found.map((found) => (
        <Order key={found.digest} found={found} writes={writes} />
      ))}
    </TextCard>
  );
}
