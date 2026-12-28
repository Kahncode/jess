// One part of How you write (setup-you-write.js): its name, where it holds, its text, and Remove, which asks first only
// when it would lose what you typed. Everywhere stays.

import { useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Warning } from "@/components/surfaces";
import { SavedSince } from "@/routes/settings/page-editor";
import { overText, type Part } from "./data";
import type { Draft } from "./use-drafts";

export interface PartFieldProps {
  part: Part;
  where: string;
  cap: number;
  draft: Draft | undefined;
  onType: (text: string) => void;
  onKeepMine: (draft: Draft) => void;
  onKeepSaved: (draft: Draft) => void;
  /** Left out: it can't be removed. */
  onRemove?: (() => void) | undefined;
}

function Remove({
  name,
  unsaved,
  onRemove,
}: {
  name: string;
  unsaved: boolean;
  onRemove: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const close = () => {
    setAsking(false);
  };
  return (
    <>
      <Button
        action="delete"
        small
        aria-label={`Remove ${name}`}
        onClick={() => {
          if (unsaved) setAsking(true);
          else onRemove();
        }}
      >
        Remove
      </Button>
      <ConfirmDialog
        open={asking}
        title={`Remove ${name}?`}
        text="What you typed in it isn't saved, and goes with it."
        confirm="Remove it"
        keep="Keep it"
        onConfirm={() => {
          close();
          onRemove();
        }}
        onClose={close}
      />
    </>
  );
}

export function PartField(props: PartFieldProps) {
  const { part, where, cap, draft, onType, onKeepMine, onKeepSaved, onRemove } = props;
  const text = draft?.text ?? part.text;
  const over = overText(text, cap);
  return (
    <section className="sec" aria-label={part.name}>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3>{part.name}</h3>
          {where && <p className="small muted">{where}</p>}
        </div>
        {onRemove && <Remove name={part.name} unsaved={draft !== undefined} onRemove={onRemove} />}
      </div>
      <textarea
        className="write"
        rows={4}
        aria-label={part.name}
        value={text}
        onChange={(event) => {
          onType(event.target.value);
        }}
      />
      {over && <Warning>Too long to save. {over}</Warning>}
      {draft?.refused && <Warning>{draft.refused}</Warning>}
      {draft?.since && (
        <SavedSince
          texts={[draft.since.text]}
          onKeepMine={() => {
            onKeepMine(draft);
          }}
          onKeepSaved={() => {
            onKeepSaved(draft);
          }}
        />
      )}
    </section>
  );
}

/** A part removed elsewhere while you were typing in it. */
export function GonePart({
  draft,
  onAddAgain,
  onDrop,
}: {
  draft: Draft;
  onAddAgain: () => void;
  onDrop: () => void;
}) {
  const { name } = draft.part;
  return (
    <section className="card" aria-label={`${name}, removed`}>
      <div>
        <h3>{name} was removed while you were writing</h3>
        <p className="small muted">This is what you typed, not saved:</p>
      </div>
      <p className="whitespace-pre-line">{draft.text}</p>
      {draft.refused && <Warning>{draft.refused}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button action="add" onClick={onAddAgain}>
          Add it again
        </Button>
        <Button action="close" onClick={onDrop}>
          Let it go
        </Button>
      </div>
    </section>
  );
}
