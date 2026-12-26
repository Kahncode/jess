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

function Approve({ card, own, ...on }: { card: Card; own?: Own } & Answering) {
  const keys = useCardKeys();
  const foot = useFoot(card);
  const payload = card.payload;
  if (payload.template !== "approve") return null;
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
  const answers: ButtonAnswer[] = [
    { id: "yes", label: payload.yes_label, action: own?.yes ?? "confirm", shortcut: keys.yes },
    ...change,
    { id: "no", label: payload.no_label, action: "close", shortcut: keys.no },
  ];
  return (
    <ApprovalCard
      title={payload.title}
      facts={payload.facts.map((fact) => ({ name: fact.label, value: fact.value }))}
      warning={payload.warning ? <Markdown text={payload.warning} /> : undefined}
      tick={payload.tick ?? undefined}
      answers={answers}
      foot={foot}
      armed={on.armed}
      onAnswer={(id, ticked) => {
        const yes = id === "yes";
        on.onAnswer(
          { template: "approve", approved: yes, ...(yes && ticked && { dont_ask_again: true }) },
          yes ? payload.yes_label : payload.no_label,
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
