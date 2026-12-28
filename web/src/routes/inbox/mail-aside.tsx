// Beside the mail cards (daily-1-mail.js): the email a card is about, whole and as text on sunken paper, what you asked,
// what was checked, and what you taught the sorting.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { ApiError, type Schemas } from "@/api/client";
import { Outside } from "@/components/surfaces";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { Approving, Asked } from "@/routes/inbox/effect-cards";
import { emailQuery, hasOwnAside, isWriteReply, pageAt } from "@/routes/inbox/mail-data";
import { whoOf } from "@/routes/inbox/mail-words";
import { recipientParts } from "@/routes/inbox/recipient-words";
import { besideOf, spokenWhen } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

function unread(error: unknown): string {
  if (error instanceof ApiError && error.status === 404)
    return "This email isn't in your mailbox any more.";
  return "I can't read your mailbox right now.";
}

type Shown = Schemas["EmailShown"];

function Letter({ email }: { email: Shown }) {
  const format = useFormat();
  const page = pageAt(email.link);
  const who = email.yours ? "You" : whoOf(email);
  return (
    <>
      <Outside source={`${who}, ${spokenWhen(format, email.at)}`}>
        <p className="outside-subject">{email.subject || "No subject"}</p>
        <p className="note-text">{email.text || "It has no text."}</p>
      </Outside>
      {page && (
        <p className="small">
          {email.cut && "There is more of it. "}
          <a className="link" href={page} target="_blank" rel="noopener noreferrer">
            Open in Gmail
          </a>
        </p>
      )}
    </>
  );
}

/** The email, read from the mailbox now. `title`: what it is to the card, when it isn't yours. */
function Email({ id, title }: { id: string; title: string }) {
  const { data, error } = useQuery(emailQuery(id));
  return (
    <Part title={data?.yours ? "What you wrote" : title}>
      {data ? (
        <Letter email={data} />
      ) : (
        <p className="muted">{error ? unread(error) : "Reading it…"}</p>
      )}
    </Part>
  );
}

function Learned({ learned }: { learned: Schemas["Learned"][] }) {
  const format = useFormat();
  const rows = learned.map(({ sender, matters, at }): [string, string] => [
    sender,
    `${matters ? "It matters" : "It doesn't matter"}, you said on ${format.shortDay(at)}`,
  ]);
  return (
    <>
      {rows.length > 0 && (
        <Part title="What I learned so far">
          <Facts rows={rows} />
        </Part>
      )}
      <p className="small muted">
        This comes once a day while I learn. After 5 days with nothing to correct, I stop by myself.
        The list stays in{" "}
        <Link className="link" to="/automations" search={{ open: "routine:mail.sort" }}>
          Automations
        </Link>
        .
      </p>
    </>
  );
}

/** What was looked at before the card came, when nothing was wrong: what is wrong is on the card itself. */
const FINE: [string, string][] = [
  ["Who it goes to", "Nothing looks wrong"],
  ["What it says", "Nothing from another client or project"],
];

/** Beside an approval about an email: writing a reply, or sending one. */
function OfEffect({ card }: { card: Card }) {
  const format = useFormat();
  const effect = besideOf(card, "effect");
  const { payload } = card;
  if (!effect || payload.template !== "approve") return null;
  const writing = isWriteReply(card);
  const wrong = Boolean(payload.warning ?? payload.large_warning ?? effect.recipient);
  return (
    <>
      {effect.email_id && (
        <Email id={effect.email_id} title={writing ? "The email" : "What you answer"} />
      )}
      {!writing && !wrong && (
        <Part title="What I checked">
          <Facts rows={FINE} />
        </Part>
      )}
      <Approving
        effect={effect}
        checked={effect.recipient ? recipientParts(format, effect.recipient) : []}
        ticks={!writing && Boolean(payload.tick) && !payload.warning && !payload.large_warning}
      />
    </>
  );
}

export function MailAside({ card }: { card: Card }) {
  if (!hasOwnAside(card)) return null;
  const message = besideOf(card, "message");
  const day = besideOf(card, "mail_day");
  if (message && !message.email_id && !message.asked) return null;
  return (
    <aside className="inbox-aside">
      <OfEffect card={card} />
      {message?.email_id && <Email id={message.email_id} title="What you answer" />}
      {message?.asked && <Asked asked={message.asked} />}
      {day && <Learned learned={day.learned} />}
      {besideOf(card, "injections") && (
        <Part title="When this comes">
          <p>
            Once a day at most, for people you&apos;ve never written to. From someone you know, the
            warning comes at once and alone.
          </p>
        </Part>
      )}
    </aside>
  );
}
