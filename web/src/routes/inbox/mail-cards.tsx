// The mail cards that aren't approvals (daily-1-mail.js): whether to write a reply, a draft you send from the mailbox
// yourself, and a message for WhatsApp. Nothing leaves Jess with them, so none uses the approval's frame.

import { type ReactNode, useId } from "react";

import { AnswerButtons } from "@/components/answer-buttons";
import { Command } from "@/components/command";
import { type ButtonAnswer, type Choice, DecisionCard } from "@/components/decision";
import { Markdown } from "@/components/markdown";
import { Warning } from "@/components/surfaces";
import { useAnswer } from "@/components/use-answer";
import { type Answering, useCardKeys } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";
import { type Message, openPage, pageAt } from "@/routes/inbox/mail-data";
import { factOf, titleOf } from "@/routes/inbox/mail-words";
import { Changeable } from "@/routes/inbox/text-change";
import { besideOf } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

type One = { card: Card } & Answering;

/** "Write a reply?": yes, yes from now on, or no. Its own question: with a yes, nothing leaves Jess. */
export function WriteReply({ card, ...on }: One) {
  const { question: keys } = useCardKeys();
  const format = useFormat();
  const { payload } = card;
  if (payload.template !== "approve") return null;
  const subject = factOf(card, "Subject");
  const options: Choice[] = [
    { id: "yes", label: "Yes, write it", note: "Suggested" },
    ...(payload.tick
      ? [{ id: "always", label: "Yes, and always write replies", line: "Sending still asks you" }]
      : []),
    { id: "no", label: "No, I'll answer it" },
  ].map((option, i) => ({ ...option, shortcut: keys[i] }));
  return (
    <DecisionCard
      question={titleOf(card)}
      why={
        <>
          {subject && <p className="muted">To &quot;{subject}&quot;. You see it before it goes.</p>}
          {payload.warning && <Markdown text={payload.warning} />}
        </>
      }
      answers={{ kind: "choose", options }}
      decideBy={{
        text: card.expires_at
          ? `No answer by ${format.when(card.expires_at)} means I write none.`
          : "No rush",
      }}
      onAnswer={(id) => {
        const always = id === "always";
        on.onAnswer(
          {
            template: "approve",
            approved: id !== "no",
            ...(always && { dont_ask_again: true }),
          },
          options.find((option) => option.id === id)?.label ?? id,
        );
      }}
      onDone={on.onDone}
    />
  );
}

interface TextCardProps {
  title: string;
  line: ReactNode;
  /** What code found to look at first. */
  warning: string | null | undefined;
  children: ReactNode;
  answers: ButtonAnswer[];
  foot?: string | undefined;
  onAnswer: (id: string) => void;
  onDone: () => void;
}

/** A text to look at on sunken paper, and its buttons. */
export function TextCard(props: TextCardProps) {
  const { title, line, warning, children, answers, foot, onAnswer, onDone } = props;
  const heading = useId();
  const { card, answer, beat, press } = useAnswer(onAnswer, onDone);
  return (
    <section ref={card} className="card" aria-labelledby={heading}>
      <div>
        <h3 id={heading}>{title}</h3>
        <p className="muted">{line}</p>
      </div>
      {warning && (
        <Warning>
          <Markdown text={warning} />
        </Warning>
      )}
      {children}
      <AnswerButtons answers={answers} answer={answer} beat={beat} onPress={press} />
      {foot && <p className="small muted">{foot}</p>}
    </section>
  );
}

const Text = ({ children }: { children: string }) => (
  <div className="card outside">
    <p className="note-text">{children}</p>
  </div>
);

function whereTo({ to, cc, bcc, account }: Message): string {
  const whom = [
    to.length ? `To ${to.join(", ")}` : "It says nobody to send it to yet",
    ...(cc.length ? [`copy to ${cc.join(", ")}`] : []),
    ...(bcc.length ? [`hidden copy to ${bcc.join(", ")}`] : []),
  ].join(", ");
  return `${whom}${account ? `, from ${account}` : ""}. You send it there.`;
}

/** Drafts only: the plain card that opens it in Gmail. It goes away by itself once you send it. */
export function MailDraft({ card, ...on }: One) {
  const { question: keys } = useCardKeys();
  const message = besideOf(card, "message")?.message;
  const { payload } = card;
  if (payload.template !== "confirm" || !message) return null;
  const page = pageAt(message.link);
  return (
    <Changeable card={card}>
      {(onOpen) => (
        <TextCard
          title={payload.title}
          line={whereTo(message)}
          warning={payload.line}
          foot="Change it here or in Gmail: it is the same draft. Once you send it, this goes away."
          answers={[
            ...(page
              ? [
                  {
                    id: "open",
                    label: "Open in Gmail",
                    action: "open-elsewhere",
                    primary: true,
                    shortcut: keys[0],
                    onOpen: () => {
                      openPage(page);
                    },
                  } as const,
                ]
              : []),
            { id: "change", label: "Change it", action: "edit", shortcut: keys[1], onOpen },
            { id: "no", label: payload.no_label, action: "close", shortcut: keys[2] },
          ]}
          onAnswer={() => {
            on.onAnswer({ template: "confirm", confirmed: false }, payload.no_label);
          }}
          onDone={on.onDone}
        >
          {message.subject && <p className="outside-subject">{message.subject}</p>}
          <Text>{message.text}</Text>
          {Boolean(message.files.length) && (
            <p className="small muted">Attached: {message.files.join(", ")}</p>
          )}
        </TextCard>
      )}
    </Changeable>
  );
}

/** What Jess can't send: it opens in WhatsApp with the text in it. Without a number there, it is copied instead. */
export function HandOff({ card, ...on }: One) {
  const { question: keys } = useCardKeys();
  const message = besideOf(card, "message")?.message;
  const { payload } = card;
  if (payload.template !== "confirm" || !message) return null;
  const page = pageAt(message.link);
  const whom = message.person ?? "them";
  const sent: ButtonAnswer = page
    ? { id: "yes", label: "Open in WhatsApp", action: "open-elsewhere", primary: true }
    : { id: "yes", label: payload.yes_label, action: "confirm", primary: true };
  return (
    <Changeable card={card}>
      {(onOpen) => (
        <TextCard
          title={`${payload.title} is ready`}
          line={
            page
              ? "I can't send on WhatsApp. It opens there with the text in it, and you press send."
              : `I know no WhatsApp number for ${whom}. Copy it, and send it yourself.`
          }
          warning={payload.line}
          answers={[
            { ...sent, shortcut: keys[0] },
            { id: "change", label: "Change it", action: "edit", shortcut: keys[1], onOpen },
            { id: "no", label: payload.no_label, action: "close", shortcut: keys[2] },
          ]}
          onAnswer={(id) => {
            const yes = id === "yes";
            if (yes && page) openPage(page);
            on.onAnswer(
              { template: "confirm", confirmed: yes },
              yes ? sent.label : payload.no_label,
            );
          }}
          onDone={on.onDone}
        >
          {page ? <Text>{message.text}</Text> : <Command wrap>{message.text}</Command>}
        </TextCard>
      )}
    </Changeable>
  );
}
