// One card of the Inbox, rendered by code from its typed payload (D48): choose, confirm and fill in as a question, and
// approve in the approval frame alone (D44, approve-card.tsx). A template this app doesn't know says so and takes no answer. Every text
// of a card is shown as text, or as Markdown made into elements: never as HTML.

import { useRouter } from "@tanstack/react-router";
import type { ReactNode } from "react";

import type { Action } from "@/components/actions";
import { type Answers, type ButtonAnswer, DecisionCard } from "@/components/decision";
import { FailureCard } from "@/components/failure";
import { Markdown } from "@/components/markdown";
import type { Formatter } from "@/lib/format";
import { AccountCard } from "@/routes/inbox/account-card";
import { AgentAdded } from "@/routes/inbox/agent-card";
import { ApproveCard } from "@/routes/inbox/approve-card";
import { type Answer, type Answering, useCardKeys } from "@/routes/inbox/answering";
import { ChangeCard } from "@/routes/inbox/change-card";
import {
  type Card,
  isAccount,
  isFound,
  isInjection,
  isKit,
  isRestoreTest,
  isStuck,
  isUncertain,
  isWeeklyReview,
} from "@/routes/inbox/data";
import { PartToKeep } from "@/routes/imports/part-in-inbox";
import { FoundThings } from "@/routes/inbox/found-card";
import { InjectionWarning, Uncertain } from "@/routes/inbox/effect-cards";
import { HandOff, MailDraft, WriteReply } from "@/routes/inbox/mail-cards";
import { isHandOff, isMailDraft, isWriteReply } from "@/routes/inbox/mail-data";
import { MailDay, Strangers } from "@/routes/inbox/mail-day";
import { KitCard } from "@/routes/inbox/kit-card";
import { besideOf, type BesideOf, FAILED, footOf } from "@/routes/inbox/time-words";
import { OfferedRule } from "@/routes/rules/offered";
import { BACKUPS, BUCKET_SETUP } from "@/routes/settings/backups-data";
import { useFormat } from "@/shell/format";
import { useAssistant } from "@/lib/theme";

function decideBy(card: Card, soon: boolean, format: Formatter) {
  const own = footOf(card, soon, format);
  if (own) return own;
  if (!card.decide_by) return { text: "No rush" };
  return { text: `Decide by ${format.when(card.decide_by)}`, soon };
}

function Unknown({ title }: { title: string | undefined }) {
  const { name } = useAssistant();
  return (
    <section className="card">
      <h3>{title ?? "A card I can't show"}</h3>
      <p className="muted">
        This app doesn&apos;t know this kind of card yet, so it can&apos;t be answered here. Open
        {name} again to get the newest version.
      </p>
    </section>
  );
}

type QuestionPayload = Exclude<Card["payload"], { template: "approve" }>;

/** A question's answers as its template draws them, and the answer each press means, with its words. */
function answersOf(
  payload: QuestionPayload,
  keys: (string | undefined)[],
): { answers: Answers; meaning: (pressed: string) => [Answer, string] } {
  if (payload.template === "choose") {
    const options = payload.options.map((option, i) => ({
      id: option.key,
      label: option.label,
      note: option.suggested ? "Suggested" : undefined,
      shortcut: keys[i],
    }));
    const label = (id: string) => options.find((option) => option.id === id)?.label ?? id;
    return {
      answers: { kind: "choose", options },
      meaning: (id) => [{ template: "choose", option: id }, label(id)],
    };
  }
  if (payload.template === "confirm") {
    const buttons: ButtonAnswer[] = [
      { id: "yes", label: payload.yes_label, action: "confirm", shortcut: keys[0] },
      { id: "no", label: payload.no_label, action: "close", shortcut: keys[1] },
    ];
    return {
      answers: { kind: "confirm", buttons },
      meaning: (id) => [
        { template: "confirm", confirmed: id === "yes" },
        id === "yes" ? payload.yes_label : payload.no_label,
      ],
    };
  }
  const field = payload.field;
  const label = field.unit ? `${field.label} (${field.unit})` : field.label;
  return {
    answers: { kind: "fill", label, numeric: field.kind === "number", date: field.kind === "date" },
    meaning: (value) => [{ template: "fill_in", value }, value],
  };
}

/** How a question is shown, beyond its card. */
interface Asking {
  soon: boolean;
  /** Its answers beside each other, when all are short. */
  across?: boolean | undefined;
  /** Leave it for later. */
  onLater?: (() => void) | undefined;
}

// The longest answer that fits beside two others
const SHORT = 18;

function beside(answers: Answers): Answers {
  return answers.kind === "choose" && answers.options.every(({ label }) => label.length <= SHORT)
    ? { ...answers, across: true }
    : answers;
}

function Question({ card, soon, across, onLater, ...on }: { card: Card } & Asking & Answering) {
  const keys = useCardKeys();
  const format = useFormat();
  const payload = card.payload;
  if (payload.template === "approve") return null;
  const { answers, meaning } = answersOf(payload, keys.question);
  const rule = besideOf(card, "rule");
  const line = payload.line && <Markdown className="muted" text={payload.line} />;
  return (
    <DecisionCard
      question={payload.title}
      why={
        rule ? (
          <div className="grid gap-3">
            {line}
            <OfferedRule beside={rule} />
          </div>
        ) : (
          line
        )
      }
      decideBy={{ ...decideBy(card, soon, format), onLater }}
      answers={across ? beside(answers) : answers}
      onAnswer={(pressed) => {
        on.onAnswer(...meaning(pressed));
      }}
      onDone={on.onDone}
    />
  );
}

/** The answers of a failure's card (jess/commands/runs/cards.py; cards.py of jess/commands/repairs; off_site.py and restore_test.py of jess/commands/backups). */
const FAILURE_ACTIONS: Record<string, Action> = {
  try_now: "run",
  stop: "close",
  replace_key: "connect",
  see_backups: "show",
  leave: "close",
  leave_out: "skip",
  try_again: "run",
  pause: "pause",
};
/** The answers that only open a page: the card stays until what failed works. */
const FAILURE_PAGES: Record<string, string> = {
  replace_key: BUCKET_SETUP,
  see_backups: BACKUPS,
};

/** A routine that keeps failing, a part of one that couldn't be mended, or a restore test that failed: its failed mark, what that means, and its answers as plain buttons. */
function Failed({ card, ...on }: { card: Card } & Answering) {
  const keys = useCardKeys();
  const router = useRouter();
  const payload = card.payload;
  if (payload.template !== "choose") return null;
  const answers: ButtonAnswer[] = payload.options.map((option, i) => {
    const page = FAILURE_PAGES[option.key];
    return {
      id: option.key,
      label: option.label,
      action: FAILURE_ACTIONS[option.key] ?? "confirm",
      shortcut: keys.question[i],
      onOpen: page ? () => void router.navigate({ href: page }) : undefined,
    };
  });
  const label = (id: string) => answers.find((answer) => answer.id === id)?.label ?? id;
  return (
    <FailureCard
      title={payload.title}
      why={payload.line ? <Markdown text={payload.line} /> : undefined}
      answers={answers}
      onAnswer={(id) => {
        on.onAnswer({ template: "choose", option: id }, label(id));
      }}
      onDone={on.onDone}
    />
  );
}

/** The weekly review: Start opens it and answers nothing, so the card stays until the review is done or skipped. */
function WeeklyReview({ card, ...on }: { card: Card } & Answering) {
  const keys = useCardKeys();
  const router = useRouter();
  const payload = card.payload;
  if (payload.template !== "choose") return null;
  const buttons = payload.options.map(({ key: id, label }, i): ButtonAnswer => {
    const answer = { id, label, shortcut: keys.question[i] };
    return id === "start"
      ? {
          ...answer,
          action: "run",
          primary: true,
          onOpen: () => void router.navigate({ href: "/review" }),
        }
      : { ...answer, action: "skip" };
  });
  return (
    <DecisionCard
      question={payload.title}
      why={payload.line && <Markdown className="muted" text={payload.line} />}
      decideBy={{ text: "It stays here until you do it or skip it." }}
      answers={{ kind: "confirm", buttons }}
      onAnswer={(id) => {
        const label = buttons.find((button) => button.id === id)?.label ?? id;
        on.onAnswer({ template: "choose", option: id }, label);
      }}
      onDone={on.onDone}
    />
  );
}

const KNOWN: readonly string[] = ["choose", "confirm", "fill_in", "approve"];

function Account({ card, soon, ...on }: { card: Card; soon: boolean } & Answering) {
  return <AccountCard card={card} decideBy={decideBy(card, soon, useFormat())} {...on} />;
}

function Added({
  soon,
  onLater,
  ...rest
}: { card: Card; beside: BesideOf<"agent"> } & Asking & Answering) {
  const when = { ...decideBy(rest.card, soon, useFormat()), onLater };
  return <AgentAdded decideBy={when} {...rest} />;
}

function Found({
  soon,
  onLater,
  ...rest
}: { card: Card; otherwise: ReactNode } & Asking & Answering) {
  const when = { ...decideBy(rest.card, soon, useFormat()), onLater };
  return <FoundThings decideBy={when} {...rest} />;
}

/** A card about mail, or a message, which has its own look. */
function mailCard(card: Card, on: Answering) {
  if (isWriteReply(card)) return <WriteReply card={card} {...on} />;
  if (isMailDraft(card)) return <MailDraft card={card} {...on} />;
  if (isHandOff(card)) return <HandOff card={card} {...on} />;
  if (besideOf(card, "mail_day")) return <MailDay card={card} {...on} />;
  if (besideOf(card, "injections")) return <Strangers card={card} {...on} />;
  return null;
}

/** A card as its template draws it. */
export function InboxCard({
  card,
  soon,
  across,
  onLater,
  ...on
}: { card: Card } & Asking & Answering) {
  const template: string = card.payload.template;
  if (!KNOWN.includes(template)) {
    const title = (card.payload as { title?: unknown }).title;
    return <Unknown title={typeof title === "string" ? title : undefined} />;
  }
  const mail = mailCard(card, on);
  if (mail) return mail;
  if (template === "approve") return <ApproveCard card={card} {...on} />;
  if (isInjection(card)) return <InjectionWarning card={card} {...on} />;
  if (isUncertain(card)) return <Uncertain card={card} {...on} />;
  if (isKit(card)) return <KitCard card={card} />;
  if (isAccount(card)) return <Account card={card} soon={soon} {...on} />;
  if (isWeeklyReview(card)) return <WeeklyReview card={card} {...on} />;
  if (card.kind === FAILED || isRestoreTest(card) || isStuck(card))
    return <Failed card={card} {...on} />;
  const change = besideOf(card, "change");
  if (change) return <ChangeCard key={card.id} card={card} beside={change} onLater={onLater} />;
  const added = besideOf(card, "agent");
  if (added) return <Added card={card} beside={added} soon={soon} onLater={onLater} {...on} />;
  const asked = <Question card={card} soon={soon} across={across} onLater={onLater} {...on} />;
  const part = besideOf(card, "import_part");
  if (part) return <PartToKeep key={card.id} beside={part} otherwise={asked} {...on} />;
  return isFound(card) ? (
    <Found card={card} soon={soon} onLater={onLater} otherwise={asked} {...on} />
  ) : (
    asked
  );
}
