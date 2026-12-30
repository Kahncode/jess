// The cards around what Jess does outside (daily-1-permissions.js): a text that seems to give it orders, an action nobody
// can be sure of, and what sits beside those two and beside an approval. Someone else's words are plain text here.

import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

import type { Schemas } from "@/api/client";
import type { ButtonAnswer } from "@/components/decision";
import { FailureCard } from "@/components/failure";
import { Icon } from "@/components/icon";
import { InjectionCard } from "@/components/injection";
import { Markdown } from "@/components/markdown";
import { Outside } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { type Answering, useCardKeys } from "@/routes/inbox/answering";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { HowWritten, WhereAgreed } from "@/routes/inbox/email-words";
import { withMeeting } from "@/routes/inbox/meeting-words";
import { hasOwnAside } from "@/routes/inbox/mail-data";
import { foundIn } from "@/routes/inbox/effect-words";
import { type BesidePart, recipientParts } from "@/routes/inbox/recipient-words";
import { besideOf, type BesideOf, spokenWhen, timeOrWhen } from "@/routes/inbox/time-words";
import { ALONE } from "@/routes/settings/alone-data";
import { useFormat } from "@/shell/format";

type One = { card: Card } & Answering;

function foundFacts(format: Formatter, { found_in }: BesideOf<"injection">): [string, string][] {
  return [
    ["Found in", foundIn(found_in)],
    ...(found_in.who ? [["From", found_in.who] as [string, string]] : []),
    ...(found_in.at ? [["Planned for", format.when(found_in.at)] as [string, string]] : []),
  ];
}

export function InjectionWarning({ card, ...on }: One) {
  const keys = useCardKeys();
  const format = useFormat();
  const beside = besideOf(card, "injection");
  const { payload } = card;
  if (payload.template !== "choose" || !beside) return null;
  const answers: ButtonAnswer[] = payload.options.map(({ key, label }, i) => ({
    id: key,
    label,
    action: key === "ignore" ? "close" : "show",
    primary: key === "ignore",
    shortcut: keys.question[i],
  }));
  return (
    <InjectionCard
      title={payload.title}
      line={payload.line ?? ""}
      facts={foundFacts(format, beside)}
      passage={beside.passage}
      answers={answers}
      onAnswer={(id) => {
        const label = answers.find((answer) => answer.id === id)?.label ?? id;
        on.onAnswer({ template: "choose", option: id }, label);
      }}
      onDone={on.onDone}
    />
  );
}

/** Not sure it happened: only you can tell, and Jess never tries it again by itself. */
export function Uncertain({ card, ...on }: One) {
  const keys = useCardKeys();
  const format = useFormat();
  const started = besideOf(card, "uncertain")?.started_at;
  const { payload } = card;
  if (payload.template !== "confirm") return null;
  const why = started
    ? `I was cut off while doing it, at ${timeOrWhen(format, started)}. Check for yourself: I won't do it twice.`
    : payload.line && <Markdown text={payload.line} />;
  return (
    <FailureCard
      title={payload.title}
      why={why}
      answers={[
        { id: "yes", label: payload.yes_label, action: "confirm", shortcut: keys.question[0] },
        { id: "no", label: payload.no_label, action: "close", shortcut: keys.question[1] },
      ]}
      onAnswer={(id) => {
        const yes = id === "yes";
        on.onAnswer(
          { template: "confirm", confirmed: yes },
          yes ? payload.yes_label : payload.no_label,
        );
      }}
      onDone={on.onDone}
    />
  );
}

function Rows({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="facts">
      {rows.map(([name, value]) => (
        <div key={name} className="contents">
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const AloneLink = () => (
  <Link className="link" to="/settings/$page" params={{ page: ALONE }}>
    What I can do alone
  </Link>
);

/** What you wrote, or an agent of yours, that a card comes from, and its chat. */
export function Asked({ asked }: { asked: Schemas["AskedIn"] }) {
  const format = useFormat();
  // An agent's chat has its name alone as a title
  const by = asked.agent ? `${asked.agent}, with its own key` : `You, in "${asked.title}"`;
  const source = `${by}, ${spokenWhen(format, asked.at)}`;
  return (
    <Part title={asked.agent ? `What ${asked.agent} asked` : "What you asked"}>
      <Outside source={source}>
        <p className="note-text">{asked.text}</p>
      </Outside>
      <p className="small">
        <Link className="link" to="/chats" search={{ open: asked.chat_id }}>
          Open the chat
        </Link>
      </p>
    </Part>
  );
}

interface ApprovingProps {
  effect: BesideOf<"effect">;
  checked: BesidePart[];
  ticks: boolean;
  /** The email that agreed its meeting. */
  agreedIn?: string | null | undefined;
}

/** Beside an approval: what you wrote that it comes from, what was checked, and what the tick means. */
export function Approving({ effect, checked, ticks, agreedIn }: ApprovingProps) {
  const { asked, message } = effect;
  return (
    <>
      {asked && <Asked asked={asked} />}
      {agreedIn && <WhereAgreed emailId={agreedIn} />}
      {checked.map(({ title, text, rows }) => (
        <Part key={title} title={title}>
          {text && <p>{text}</p>}
          {rows && <Facts rows={rows} />}
        </Part>
      ))}
      {ticks && (
        <Part title="If you tick the box">
          <Rows
            rows={[
              ["From then on", "I do it and tell you after"],
              ["Still asks", "Anything else, and this one when something looks wrong"],
              ["Take it back", <AloneLink key="alone" />],
            ]}
          />
        </Part>
      )}
      {message && <HowWritten />}
    </>
  );
}

const KEPT: Partial<Record<BesideOf<"injection">["found_in"]["place"], string>> = {
  event: "The event stays in your calendar. I don't use this text",
  capture: "What you added stays. I don't use this text",
  source: "The file stays. I don't use this text",
  page: "The page stays in the Brain. I don't use this text",
};

function Warned({ found_in }: BesideOf<"injection">) {
  return (
    <>
      <Part title="What this means">
        <p>
          Someone may be trying to use me against you. If you don&apos;t know the sender, ignore it
          and don&apos;t open its links.
        </p>
      </Part>
      <Part title="If you choose">
        <Rows
          rows={[
            ["Ignore it", KEPT[found_in.place] ?? "It stays where it is. I don't use this text"],
            [
              "Read it anyway",
              "I read it as someone else's words. Sending to anyone new still asks you",
            ],
          ]}
        />
      </Part>
    </>
  );
}

function ToCheck({ approved, facts, page }: BesideOf<"uncertain">) {
  return (
    <>
      <Part title={approved ? "What you approved" : "What I was doing"}>
        <Facts rows={facts.map(({ label, value }) => [label, value])} />
      </Part>
      {page && (
        <p>
          <a className="link" href={page} target="_blank" rel="noopener noreferrer">
            <Icon name="external" /> Open it in Google Calendar
          </a>
        </p>
      )}
    </>
  );
}

/** Beside the card open, when it is about something Jess would do, or did, outside. */
export function EffectAside({ card }: { card: Card }) {
  const format = useFormat();
  const effect = besideOf(card, "effect");
  const injection = besideOf(card, "injection");
  const uncertain = besideOf(card, "uncertain");
  const { payload } = card;
  const ticks =
    payload.template === "approve" &&
    Boolean(payload.tick && !payload.warning && !payload.large_warning);
  const ofGuest = effect?.recipient ? recipientParts(format, effect.recipient) : [];
  const checked = withMeeting(ofGuest, effect?.meeting);
  const says = effect?.asked ?? effect?.email_id ?? effect?.message;
  const approving = effect && (says ?? (checked.length > 0 || ticks));
  // An email's are beside the email itself (mail-aside.tsx)
  if (hasOwnAside(card)) return null;
  if (!injection && !uncertain && !approving) return null;
  return (
    <aside className="inbox-aside">
      {effect && (
        <Approving
          effect={effect}
          checked={checked}
          ticks={ticks}
          agreedIn={effect.message ? null : effect.email_id}
        />
      )}
      {injection && <Warned {...injection} />}
      {uncertain && <ToCheck {...uncertain} />}
    </aside>
  );
}
