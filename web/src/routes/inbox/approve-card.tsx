// The Inbox's approvals, the same in a chat: the one place that fills the approval's frame (D44; web/tests/rules.test.ts).
// All of it comes from the payload, which code wrote from the real action. What the card is about but isn't the action
// (your message, someone else's words) stays out of it. Change it opens under the frame.

import { type SubmitEvent, useState } from "react";

import type { Action } from "@/components/actions";
import { ApprovalCard } from "@/components/approval";
import { Button } from "@/components/button";
import type { ButtonAnswer } from "@/components/decision";
import { Field } from "@/components/field";
import { Markdown } from "@/components/markdown";
import { type Answering, useCardKeys } from "@/routes/inbox/answering";
import { ChangeKept } from "@/routes/inbox/backup-cards";
import { type Card, isCleanup, isEffect, isUpdate } from "@/routes/inbox/data";
import { footOf } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

/** What an approval's kind draws its own way. */
interface Own {
  yes?: Action;
  onChange: () => void;
}

function useFoot(card: Card): string {
  const format = useFormat();
  const own = footOf(card, false, format)?.text;
  if (own) return own;
  if (isUpdate(card)) return "No answer means it waits. The next version asks again.";
  return card.expires_at
    ? `Expires ${format.when(card.expires_at)}. No answer means no.`
    : "Nothing happens without your yes.";
}

type Approval = Extract<Card["payload"], { template: "approve" }>;

/**
 * The buttons. Under a large warning (D133) the safe one is first, nothing can be changed, and only no has a key: the
 * inbox's keys press the button that shows them, so going fast never sends to an address that doesn't fit.
 */
function useAnswers({ large_warning, yes_label, no_label }: Approval, own?: Own): ButtonAnswer[] {
  const keys = useCardKeys();
  const yes: ButtonAnswer = { id: "yes", label: yes_label, action: own?.yes ?? "confirm" };
  const no: ButtonAnswer = { id: "no", label: no_label, action: "close", shortcut: keys.no };
  if (large_warning) {
    const usual = large_warning.usual_label;
    return usual ? [{ id: "usual", label: usual, action: "confirm" }, yes, no] : [no, yes];
  }
  const change: ButtonAnswer[] = own
    ? [
        {
          id: "change",
          label: "Change it",
          action: "edit",
          shortcut: keys.change,
          onOpen: own.onChange,
        },
      ]
    : [];
  return [{ ...yes, shortcut: keys.yes }, ...change, no];
}

function Approve({ card, ...on }: { card: Card; own?: Own } & Answering) {
  return card.payload.template === "approve" ? (
    <Filled card={card} payload={card.payload} {...on} />
  ) : null;
}

function Filled({
  card,
  payload,
  own,
  ...on
}: { card: Card; payload: Approval; own?: Own } & Answering) {
  const foot = useFoot(card);
  const answers = useAnswers(payload, own);
  return (
    <ApprovalCard
      title={payload.title}
      facts={payload.facts.map((fact) => ({
        name: fact.label,
        value: fact.value,
        note: fact.note,
      }))}
      warning={payload.warning ? <Markdown text={payload.warning} /> : undefined}
      largeWarning={payload.large_warning ?? undefined}
      tick={payload.tick ?? undefined}
      answers={answers}
      foot={foot}
      armed={on.armed}
      onAnswer={(id, ticked) => {
        const usual = id === "usual";
        const yes = usual || id === "yes";
        on.onAnswer(
          {
            template: "approve",
            approved: yes,
            ...(yes && ticked && { dont_ask_again: true }),
            ...(usual && { to_usual: true }),
          },
          answers.find((answer) => answer.id === id)?.label ?? id,
        );
      }}
      onDone={on.onDone}
    />
  );
}

/** What to do instead: a new instruction, which comes back as a card of its own (D16). */
function Instead({ onSay, onClose }: { onSay: (reason: string) => void; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (reason.trim()) onSay(reason.trim());
  };
  return (
    <form className="grid gap-3" onSubmit={submit}>
      <Field
        label="What should change?"
        hint="I do nothing yet. I come back with a new card."
        value={reason}
        maxLength={2000}
        autoFocus
        required
        onChange={(event) => {
          setReason(event.target.value);
        }}
      />
      <div className="flex gap-2">
        <Button type="submit" variant="primary" action="edit">
          Change it this way
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it as it is
        </Button>
      </div>
    </form>
  );
}

/** An approval as its kind draws it: Change it opens how much of the backups to keep, or what an effect should be. */
export function ApproveCard({ card, ...on }: { card: Card } & Answering) {
  const [changing, setChanging] = useState(false);
  const cleanup = isCleanup(card);
  if (!cleanup && !isEffect(card)) return <Approve card={card} {...on} />;
  const own: Own = {
    ...(cleanup && { yes: "delete" }),
    onChange: () => {
      setChanging(true);
    },
  };
  return (
    <div className="grid gap-4">
      <Approve card={card} own={own} {...on} />
      {changing && cleanup && <ChangeKept card={card} />}
      {changing && !cleanup && (
        <Instead
          onSay={(reason) => {
            on.onAnswer({ template: "approve", approved: false, reason }, "Change it");
            on.onDone();
          }}
          onClose={() => {
            setChanging(false);
          }}
        />
      )}
    </div>
  );
}
