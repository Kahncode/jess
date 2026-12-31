// A part of your own being written (jess-automations.js, "Writing a part"): its name, what you want, where it is kept,
// and Try it now, which shows what it gives before it is saved. What is typed is the page's, which asks before losing it.

import { type SubmitEvent, useId, useRef, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { overText } from "@/routes/writing/data";
import { LeaveIt } from "@/shell/ask-before-leaving";
import type { OwnPart } from "./data";
import { KeptOn } from "./kept-on";
import { TryResult } from "./trying";
import { ownPart, type TypedPart } from "./typed-part";
import { useTry } from "./use-try";
import { refusal, type RoutineWrites } from "./writes";

// jess/db/routine_models.py
const NAME_LENGTH = 100;
const WORDS_LENGTH = 4000;

export interface WritingPartProps {
  typed: TypedPart;
  onType: (typed: TypedPart) => void;
  unsaved: boolean;
  /** You answer its routine: it is a chat there. */
  answered: boolean;
  writes: RoutineWrites;
  /** Throws the API's refusal. */
  onSave: (part: OwnPart) => Promise<void> | void;
  onLeave: () => void;
  /** Of one that is there already. */
  onRemove?: (() => Promise<void> | void) | undefined;
}

/** Sending one thing at a time, and why it was refused. */
function useSending() {
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (what: () => Promise<void> | void) => {
    if (busy) return;
    setRefused("");
    setBusy(true);
    try {
      await what();
    } catch (error) {
      setRefused(refusal(error));
      setBusy(false);
    }
  };
  return { refused, setRefused, busy, send };
}

type Typing = Pick<WritingPartProps, "typed" | "onType">;

/** Its name and what you want, with a warning when that is too long. */
function NameAndWords({ typed, onType, over }: Typing & { over: string }) {
  const id = useId();
  return (
    <>
      <Field
        label="Name"
        placeholder="Emotional check-in"
        required
        autoFocus
        autoComplete="off"
        maxLength={NAME_LENGTH}
        value={typed.name}
        onChange={(event) => {
          onType({ ...typed, name: event.target.value });
        }}
      />
      <div className="grid gap-1">
        <label className="label" htmlFor={id}>
          What you want
        </label>
        <textarea
          id={id}
          className="write"
          rows={4}
          required
          value={typed.words}
          onChange={(event) => {
            onType({ ...typed, words: event.target.value });
          }}
        />
      </div>
      {over && <Warning>Too long to save. {over}</Warning>}
    </>
  );
}

interface ButtonsProps extends Pick<WritingPartProps, "unsaved" | "onLeave"> {
  busy: boolean;
  trying: boolean;
  onTry: () => void;
  onRemove: (() => void) | undefined;
}

function Buttons({ busy, trying, onTry, unsaved, onLeave, onRemove }: ButtonsProps) {
  return (
    <div className="flex flex-wrap gap-2">
      <Button type="submit" action="confirm" variant="primary" aria-disabled={busy || undefined}>
        Save
      </Button>
      <Button action="run" aria-disabled={trying || undefined} onClick={onTry}>
        Try it now
      </Button>
      <LeaveIt unsaved={unsaved} onLeave={onLeave} />
      {onRemove && (
        <Button action="delete" variant="delete" onClick={onRemove}>
          Remove it
        </Button>
      )}
    </div>
  );
}

export function WritingPart(props: WritingPartProps) {
  const { typed, onType, unsaved, answered, writes, onSave, onLeave, onRemove } = props;
  const form = useRef<HTMLFormElement>(null);
  const trying = useTry(writes);
  const { refused, setRefused, busy, send } = useSending();
  const part = ownPart(typed);
  const over = overText(typed.words, WORDS_LENGTH);
  const isWritten = () => {
    if (form.current?.reportValidity() === false || over) return false;
    if (part.name && part.words) return true;
    setRefused("Give it a name, and say what you want.");
    return false;
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!busy && isWritten()) void send(() => onSave(part));
  };
  return (
    <form ref={form} className="card" aria-label="A part of your own" onSubmit={submit}>
      <h3>A part of your own</h3>
      <NameAndWords typed={typed} onType={onType} over={over} />
      <KeptOn typed={typed} onType={onType} />
      <TryResult trying={trying} now={part} answered={answered} />
      {refused && <Warning>{refused}</Warning>}
      <Buttons
        busy={busy}
        trying={trying.working}
        onTry={() => {
          if (!trying.working && isWritten()) void trying.start(part);
        }}
        unsaved={unsaved}
        onLeave={onLeave}
        onRemove={onRemove && (() => void send(onRemove))}
      />
    </form>
  );
}
