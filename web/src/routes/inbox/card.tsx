// One card of the Inbox, rendered by code from its typed payload (D48): choose, confirm and fill in as a question, and
// approve in the approval frame alone (D44). A template this app doesn't know says so and takes no answer. Every text
// of a card is shown as text, or as Markdown made into elements: never as HTML.

import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import type { Action } from "@/components/actions";
import { ApprovalCard } from "@/components/approval";
import { type Answers, type ButtonAnswer, DecisionCard } from "@/components/decision";
import { FailureCard } from "@/components/failure";
import { Markdown } from "@/components/markdown";
import type { Formatter } from "@/lib/format";
import { AccountCard } from "@/routes/inbox/account-card";
import { ChangeKept } from "@/routes/inbox/backup-cards";
import {
  type Card,
  isAccount,
  isCleanup,
  isKit,
  isRestoreTest,
  isUpdate,
} from "@/routes/inbox/data";
import { KitCard } from "@/routes/inbox/kit-card";
import { besideOf, FAILED, footOf } from "@/routes/inbox/time-words";
import { OfferedRule } from "@/routes/rules/offered";
import { BACKUPS, BUCKET_SETUP } from "@/routes/settings/backups-data";
import { useFormat } from "@/shell/format";
import { useShortcutKey } from "@/shell/shortcut-registry";
import { useAssistant } from "@/lib/theme";

type Answer = Card["answer"] & object;

export interface Answering {
  /** The answer, and what it is in words. */
  onAnswer: (answer: Answer, label: string) => void;
  onDone: () => void;
  /** Whether a press counts now; see `ApprovalCard`. */
  armed: () => boolean;
}

/** The keys of a question's answers, in order, and of an approval's: they never share one. */
function useKeys() {
  const question = [useShortcutKey("one"), useShortcutKey("two"), useShortcutKey("three")];
  const change = useShortcutKey("change");
  return { question, yes: useShortcutKey("yes"), change, no: useShortcutKey("no") };
}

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
  const keys = useKeys();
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

/** What an approval's kind draws its own way. */
interface Own {
  yes: Action;
  onChange: () => void;
}

function Approve({ card, own, ...on }: { card: Card; own?: Own } & Answering) {
  const keys = useKeys();
  const format = useFormat();
  const payload = card.payload;
  if (payload.template !== "approve") return null;
  const answers: ButtonAnswer[] = [
    { id: "yes", label: payload.yes_label, action: own?.yes ?? "confirm", shortcut: keys.yes },
    ...(own
      ? [
          {
            id: "change",
            label: "Change it",
            action: "edit" as const,
            shortcut: keys.change,
            onOpen: own.onChange,
          },
        ]
      : []),
    { id: "no", label: payload.no_label, action: "close", shortcut: keys.no },
  ];
  const foot = isUpdate(card)
    ? "No answer means it waits. The next version asks again."
    : card.expires_at
      ? `Expires ${format.when(card.expires_at)}. No answer means no.`
      : "Nothing happens without your yes.";
  return (
    <ApprovalCard
      title={payload.title}
      facts={payload.facts.map((fact) => ({ name: fact.label, value: fact.value }))}
      warning={payload.warning ? <Markdown text={payload.warning} /> : undefined}
      answers={answers}
      foot={footOf(card, false, format)?.text ?? foot}
      armed={on.armed}
      onAnswer={(id) => {
        const yes = id === "yes";
        on.onAnswer(
          { template: "approve", approved: yes },
          yes ? payload.yes_label : payload.no_label,
        );
      }}
      onDone={on.onDone}
    />
  );
}

/** Deleting old backups: Change it opens how much to keep, under the card. */
function Cleanup({ card, ...on }: { card: Card } & Answering) {
  const [changing, setChanging] = useState(false);
  const own: Own = {
    yes: "delete",
    onChange: () => {
      setChanging(true);
    },
  };
  return (
    <>
      <Approve card={card} own={own} {...on} />
      {changing && <ChangeKept card={card} />}
    </>
  );
}

/** The answers of a failure's card (jess/commands/runs/cards.py; off_site.py and restore_test.py of jess/commands/backups). */
const FAILURE_ACTIONS: Record<string, Action> = {
  try_now: "run",
  stop: "close",
  replace_key: "connect",
  see_backups: "show",
  leave: "close",
};
/** The answers that only open a page: the card stays until what failed works. */
const FAILURE_PAGES: Record<string, string> = {
  replace_key: BUCKET_SETUP,
  see_backups: BACKUPS,
};

/** A routine that keeps failing, or a restore test that failed: its failed mark, what that means, and its answers as plain buttons. */
function Failed({ card, ...on }: { card: Card } & Answering) {
  const keys = useKeys();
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

const KNOWN: readonly string[] = ["choose", "confirm", "fill_in", "approve"];

function Account({ card, soon, ...on }: { card: Card; soon: boolean } & Answering) {
  return <AccountCard card={card} decideBy={decideBy(card, soon, useFormat())} {...on} />;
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
  if (isCleanup(card)) return <Cleanup card={card} {...on} />;
  if (template === "approve") return <Approve card={card} {...on} />;
  if (isKit(card)) return <KitCard card={card} />;
  if (isAccount(card)) return <Account card={card} soon={soon} {...on} />;
  if (card.kind === FAILED || isRestoreTest(card)) return <Failed card={card} {...on} />;
  return <Question card={card} soon={soon} across={across} onLater={onLater} {...on} />;
}
