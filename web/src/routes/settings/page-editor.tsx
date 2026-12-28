// A page you write for Jess to read (setup-notices.js; features §6, §16b), with how full it is. A save names the version
// it started from; when another was saved since, you keep one.

import { useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { Card, Meter, Warning } from "@/components/surfaces";
import { refusalText } from "@/routes/settings/data";

/** Its texts, by the name the API gives each. */
type Texts<K extends string> = Record<K, string>;

export interface PageField<K extends string> {
  name: K;
  label: string;
  /** Its label is shown above it, when it isn't alone under its title. */
  shown?: boolean;
}

export interface PageEditorProps<K extends string> {
  fields: readonly PageField<K>[];
  texts: Texts<K>;
  /** The version a save starts from; null: never saved. */
  revision: string | null;
  cap: number;
  /** Saves it and shows what Jess then holds. It throws the API's refusal. */
  onSave: (texts: Texts<K>, base: string | null) => Promise<void>;
  /** Reads again what Jess holds. */
  onReload: () => Promise<void>;
}

/** What is typed, from the version it started from. */
interface Draft<K extends string> {
  texts: Texts<K>;
  base: string | null;
}

function usePage<K extends string>(props: PageEditorProps<K>) {
  const { fields, texts, revision, onSave, onReload } = props;
  const [draft, setDraft] = useState<Draft<K> | null>(null);
  const [since, setSince] = useState<Draft<K> | null>(null);
  const [refused, setRefused] = useState("");
  const send = async (sent: Draft<K>) => {
    setRefused("");
    try {
      await onSave(sent.texts, sent.base);
      setDraft(null);
      setSince(null);
    } catch (error) {
      if (error instanceof ApiError && error.code === "body_changed") {
        const { current } = error.body as { current: Texts<K> & { revision_id: string | null } };
        setSince({ texts: current, base: current.revision_id });
      } else setRefused(refusalText(error, { too_long: "It is too long, so nothing was saved." }));
    }
  };
  return {
    texts: draft?.texts ?? texts,
    changed: draft !== null && fields.some(({ name }) => draft.texts[name] !== texts[name]),
    since,
    refused,
    type: (name: K, text: string) => {
      setDraft({
        texts: { ...(draft?.texts ?? texts), [name]: text },
        base: draft ? draft.base : revision,
      });
    },
    save: () => (draft ? send(draft) : Promise.resolve()),
    keepMine: () =>
      draft && since ? send({ texts: draft.texts, base: since.base }) : Promise.resolve(),
    keepSaved: async () => {
      setDraft(null);
      setSince(null);
      await onReload();
    },
  };
}

/** The page was saved elsewhere while you were writing: you keep one of the two. */
export function SavedSince({
  texts,
  onKeepMine,
  onKeepSaved,
}: {
  texts: string[];
  onKeepMine: () => void;
  onKeepSaved: () => void;
}) {
  return (
    <Card label="Saved since">
      <div>
        <h3>This changed while you were writing. Which do you keep?</h3>
        <p className="small muted">Yours is above, not saved yet. This one was saved since:</p>
      </div>
      <p className="whitespace-pre-line">
        {texts.filter(Boolean).join("\n\n") || "Nothing: it was emptied."}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" onClick={onKeepMine}>
          Keep mine
        </Button>
        <Button action="undo" onClick={onKeepSaved}>
          Keep the saved one
        </Button>
      </div>
    </Card>
  );
}

function Full({ length, cap }: { length: number; cap: number }) {
  const over = length - cap;
  return (
    <Meter
      label={over > 0 ? "Too long" : "I read all of it in every conversation"}
      value={`${String(Math.round((length / cap) * 100))}% full`}
      share={length / cap}
      reached={over > 0}
      note={
        over > 0
          ? `Take out ${String(over)} ${over === 1 ? "character" : "characters"} to save it.`
          : undefined
      }
    />
  );
}

export function PageEditor<K extends string>(props: PageEditorProps<K>) {
  const { fields, cap } = props;
  const page = usePage(props);
  // As the API counts them: characters, not the halves some are kept in
  const length = fields.reduce((sum, { name }) => sum + Array.from(page.texts[name]).length, 0);
  return (
    <form
      className="sec"
      onSubmit={(event) => {
        event.preventDefault();
        void page.save();
      }}
    >
      {fields.map(({ name, label, shown }) => (
        <label key={name} className="grid gap-1">
          {shown && <span className="label">{label}</span>}
          <textarea
            className="write"
            aria-label={label}
            rows={6}
            value={page.texts[name]}
            onChange={(event) => {
              page.type(name, event.target.value);
            }}
          />
        </label>
      ))}
      <Full length={length} cap={cap} />
      {page.refused && <Warning>{page.refused}</Warning>}
      {page.since ? (
        <SavedSince
          texts={fields.map(({ name }) => page.since?.texts[name] ?? "")}
          onKeepMine={() => void page.keepMine()}
          onKeepSaved={() => void page.keepSaved()}
        />
      ) : (
        <div>
          <Button type="submit" action="confirm" disabled={!page.changed || length > cap}>
            Save
          </Button>
        </div>
      )}
    </form>
  );
}
