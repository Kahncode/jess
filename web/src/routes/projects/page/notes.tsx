// The notes of an item (plan-item-2-page.js, plan-item-1-more.js): Markdown, edited as text. A save names the revision
// it started from; when the notes changed since, both versions show, and you keep one or edit both together. What you
// typed stays on this device until then, also after a reload.

import { useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import type { Detail } from "../data";
import { Markdown } from "../markdown";
import { useItemWrites } from "../writes";
import { type Draft, forgetDraft, keepDraft, readDraft } from "./drafts";

interface VersionProps {
  title: string;
  note: string;
  text: string;
  /** The other version: what this one doesn't share with it is marked. */
  other: string;
  keep: string;
  onKeep: () => void;
}

function Version({ title, note, text, other, keep, onKeep }: VersionProps) {
  return (
    <div className="card" role="group" aria-label={title}>
      <div>
        <h3>{title}</h3>
        <p className="small muted">{note}</p>
      </div>
      <Markdown text={text} other={other} />
      <div>
        <Button action="confirm" onClick={onKeep}>
          {keep}
        </Button>
      </div>
    </div>
  );
}

interface ConflictProps {
  draft: Draft;
  saved: string;
  onKeepMine: () => void;
  onKeepSaved: () => void;
  onBoth: () => void;
}

function Conflict({ draft, saved, onKeepMine, onKeepSaved, onBoth }: ConflictProps) {
  return (
    <section className="p-section" aria-label="Notes">
      <h2>Notes</h2>
      <p>
        These notes changed while you were writing. Yours aren&apos;t saved yet: which do you keep?
      </p>
      <div className="p-versions">
        <Version
          title="Yours"
          note="Not saved"
          text={draft.body}
          other={saved}
          keep="Keep yours"
          onKeep={onKeepMine}
        />
        <Version
          title="Saved since"
          note="Saved while you were writing"
          text={saved}
          other={draft.body}
          keep="Keep this one"
          onKeep={onKeepSaved}
        />
      </div>
      <div>
        <Button action="edit" onClick={onBoth}>
          Edit both together
        </Button>
      </div>
    </section>
  );
}

function Editor({
  draft,
  onChange,
  onSave,
  onCancel,
}: {
  draft: Draft;
  onChange: (body: string) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  return (
    <section className="p-section" aria-label="Notes">
      <h2>Notes</h2>
      <textarea
        className="p-notes-edit"
        aria-label="Notes, in Markdown"
        value={draft.body}
        autoFocus
        onChange={(event) => {
          onChange(event.target.value);
        }}
      />
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" onClick={onSave}>
          Save
        </Button>
        <Button action="close" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </section>
  );
}

/** The draft of these notes, kept on this device as it changes. */
function useDraft(itemId: string) {
  const [draft, setDraft] = useState<Draft | null>(() => readDraft(itemId));
  const set = (next: Draft | null) => {
    setDraft(next);
    if (next) keepDraft(itemId, next);
    else forgetDraft(itemId);
  };
  return [draft, set] as const;
}

/** Saving the notes from the revision they started from: refused, both versions are kept to choose from. */
function useSave(item: Detail, setDraft: (draft: Draft | null) => void) {
  const writes = useItemWrites();
  const [failed, setFailed] = useState(false);
  const save = async (body: string, base: string | null) => {
    setFailed(false);
    try {
      await writes.saveBody(item.id, body, base);
      setDraft(null);
    } catch (error) {
      if (error instanceof ApiError && error.code === "body_changed")
        setDraft({ body, base, conflict: true });
      else setFailed(true);
    }
  };
  return { save, failed };
}

export function Notes({ item }: { item: Detail }) {
  const [draft, setDraft] = useDraft(item.id);
  const { save, failed } = useSave(item, setDraft);
  const warning = failed && (
    <Warning>I couldn&apos;t save the notes. They are kept here: try again.</Warning>
  );
  const shown = draft?.conflict ? (
    <Conflict
      draft={draft}
      saved={item.body}
      onKeepMine={() => void save(draft.body, item.body_revision_id)}
      onKeepSaved={() => {
        setDraft(null);
      }}
      onBoth={() => {
        setDraft({ body: `${draft.body.trimEnd()}\n\n${item.body}`, base: item.body_revision_id });
      }}
    />
  ) : draft ? (
    <Editor
      draft={draft}
      onChange={(body) => {
        setDraft({ ...draft, body });
      }}
      onSave={() => void save(draft.body, draft.base)}
      onCancel={() => {
        setDraft(null);
      }}
    />
  ) : (
    <Shown
      item={item}
      onEdit={() => {
        setDraft({ body: item.body, base: item.body_revision_id });
      }}
    />
  );
  return (
    <>
      {shown}
      {warning}
    </>
  );
}

function Shown({ item, onEdit }: { item: Detail; onEdit: () => void }) {
  const dropped = item.status === "dropped";
  if (!item.body.trim())
    return dropped ? null : (
      <button type="button" className="p-adddoc" onClick={onEdit}>
        Write a note
      </button>
    );
  return (
    <section className="p-section" aria-label="Notes">
      <div className="flex items-center gap-2">
        <h2 className="grow">Notes</h2>
        {!dropped && (
          <Button action="edit" small onClick={onEdit}>
            Edit
          </Button>
        )}
      </div>
      <Markdown text={item.body} />
    </section>
  );
}
