// Typing what you add (daily-5-capture.js, Adding): Enter saves it and empties the field at once, for the next. `#`,
// `@` and `p1` to `p4` are picked from a list; a long text pasted is one note, and a picture is attached, pasted or
// dropped.

import {
  type ClipboardEvent,
  type KeyboardEvent,
  type SubmitEvent,
  useId,
  useRef,
  useState,
} from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { PICTURE_TYPES } from "@/lib/pictures";
import { type Pick, picked, readLine, suggest, type Suggestions } from "@/lib/shortcuts";
import { AddedList } from "@/shell/adding/added";
import { EMPTY, useAdding } from "@/shell/adding/context";
import { MicButton } from "@/shell/adding/mic";
import type { usePictures } from "@/shell/adding/pictures";
import { useNames } from "@/shell/adding/queries";
import { WaitingLine } from "@/shell/adding/waiting";
import { WAITS } from "@/shell/adding/words";
import { useSpace } from "@/shell/space";

// As the server has it (jess/commands/captures/adding.py): anything longer is a note, not a line
const LINE = 500;
const ICONS = { project: "folder", label: "pin", priority: "list" } as const;

/** The line, what was picked in it, and the list under it. */
function useLine() {
  const { draft, setDraft } = useAdding();
  const names = useNames();
  // Where the word being typed ends; null once the list was closed
  const [caret, setCaret] = useState<number | null>(null);
  // Not kept: your projects may arrive after the first letters
  const found: Suggestions | null = caret === null ? null : suggest(draft.text, caret, names);
  const [active, setActive] = useState(0);
  const type = (text: string, at: number) => {
    // Emptied, nothing pasted or picked is left in it
    setDraft((was) => (text ? { ...was, text } : EMPTY));
    setCaret(at);
    setActive(0);
  };
  /** Where the caret is then. */
  const choose = (pick: Pick): number => {
    if (!found) return draft.text.length;
    const next = picked(draft.text, found, pick);
    setDraft((was) => ({ ...was, text: next.text, picks: [...was.picks, pick] }));
    setCaret(null);
    return next.caret;
  };
  const clear = () => {
    setDraft(() => EMPTY);
    setCaret(null);
  };
  const close = () => {
    setCaret(null);
  };
  return { found, active, setActive, type, choose, clear, close };
}

type Line = ReturnType<typeof useLine>;

function useAddLine(line: Line) {
  const { draft, addText } = useAdding();
  const spaceId = useSpace();
  const [lost, setLost] = useState<string | null>(null);
  const add = () => {
    // Typed whole, "p1" or "#Home" needs no second Enter
    const [first] = line.found?.whole ? line.found.picks : [];
    const { text, ...said } = readLine(draft.text, first ? [...draft.picks, first] : draft.picks);
    if (!text) return;
    line.clear();
    setLost(null);
    addText(text, draft.pasted ? "pasted" : "typed", { spaceId, ...said }).catch(() => {
      setLost(text);
    });
  };
  return { add, lost };
}

function Picks({
  line: { found, active },
  id,
  onPick,
}: {
  line: Line;
  id: string;
  onPick: (pick: Pick) => void;
}) {
  return (
    <div className="add-picks" role="listbox" id={id} aria-label="Suggestions">
      {found?.picks.map((pick, i) => (
        <div
          key={pick.id}
          id={`${id}-${String(i)}`}
          role="option"
          className="add-pick"
          aria-selected={i === active}
          onPointerDown={(event) => {
            // The field keeps the focus, and the phone its keyboard
            event.preventDefault();
          }}
          onClick={() => {
            onPick(pick);
          }}
        >
          <Icon name={ICONS[pick.kind]} />
          {pick.name}
        </div>
      ))}
    </div>
  );
}

/** The keys of the list, while it is open: the arrows, Enter or Tab to pick, Escape to leave it. */
function useListKeys({ found, active, setActive, close }: Line, onPick: (pick: Pick) => void) {
  return (event: KeyboardEvent) => {
    if (!found || event.nativeEvent.isComposing) return;
    const many = found.picks.length;
    const pick = found.picks[active];
    if (event.key === "ArrowDown") setActive((active + 1) % many);
    else if (event.key === "ArrowUp") setActive((active + many - 1) % many);
    else if (event.key === "Escape") close();
    else if (pick && (event.key === "Tab" || (event.key === "Enter" && !(found.whole && !active))))
      onPick(pick);
    else return;
    event.preventDefault();
    event.stopPropagation();
  };
}

function LineField({ line, onPaste }: { line: Line; onPaste: (event: ClipboardEvent) => void }) {
  const { draft } = useAdding();
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const pick = (one: Pick) => {
    let caret = 0;
    // Written at once: a key typed right after comes after it
    flushSync(() => {
      caret = line.choose(one);
    });
    input.current?.focus();
    input.current?.setSelectionRange(caret, caret);
  };
  const onKeyDown = useListKeys(line, pick);
  return (
    <>
      <div className="add-row">
        <div className="field">
          <input
            ref={input}
            role="combobox"
            aria-label="Add something"
            aria-expanded={line.found !== null}
            aria-controls={id}
            aria-autocomplete="list"
            aria-activedescendant={line.found ? `${id}-${String(line.active)}` : undefined}
            placeholder="Add something"
            autoComplete="off"
            enterKeyHint="done"
            autoFocus
            value={draft.text}
            onChange={({ target }) => {
              line.type(target.value, target.selectionStart ?? target.value.length);
            }}
            onKeyDown={onKeyDown}
            onPaste={onPaste}
          />
        </div>
        <MicButton />
        <Button type="submit" variant="primary" action="add" aria-label="Add">
          <span className="wide">Add</span>
        </Button>
      </div>
      <Picks line={line} id={id} onPick={pick} />
    </>
  );
}

/** A long text pasted: shown whole, to add as one note. */
function NoteField({ onAdd }: { onAdd: () => void }) {
  const { draft, setDraft } = useAdding();
  return (
    <div className="add-note">
      <textarea
        className="write"
        rows={6}
        aria-label="Add this as one note"
        autoFocus
        value={draft.text}
        onChange={({ target }) => {
          setDraft((was) => (target.value ? { ...was, text: target.value } : EMPTY));
        }}
        onPaste={() => {
          setDraft((was) => ({ ...was, pasted: true }));
        }}
        onKeyDown={(event) => {
          if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
          event.preventDefault();
          onAdd();
        }}
      />
      <Button type="submit" variant="primary" action="add">
        Add as one note
      </Button>
    </div>
  );
}

function Attach({ onFiles }: { onFiles: (files: readonly File[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        hidden
        multiple
        accept={PICTURE_TYPES.join(",")}
        aria-label="Pictures to attach"
        onChange={({ target }) => {
          onFiles([...(target.files ?? [])]);
          target.value = "";
        }}
      />
      <Button action="choose-file" small onClick={() => input.current?.click()}>
        Attach
      </Button>
    </>
  );
}

export function Typing({ pictures }: { pictures: ReturnType<typeof usePictures> }) {
  const { draft, setDraft, why, kept } = useAdding();
  const line = useLine();
  const { add, lost } = useAddLine(line);
  const note = draft.text.includes("\n") || draft.text.length > LINE;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    add();
  };
  const onPaste = (event: ClipboardEvent) => {
    const files = [...event.clipboardData.files];
    const text = event.clipboardData.getData("text/plain");
    if (!text && files.length) {
      event.preventDefault();
      pictures.take(files);
      return;
    }
    setDraft((was) => ({ ...was, pasted: true }));
    if (!text.trim().includes("\n")) return;
    // A field of one line would join them
    event.preventDefault();
    setDraft((was) => ({ ...was, text: [was.text, text].filter(Boolean).join("\n") }));
  };
  return (
    <div className="adding">
      <form className="add-form" onSubmit={submit}>
        {note ? <NoteField onAdd={add} /> : <LineField line={line} onPaste={onPaste} />}
        <div className="add-under">
          <span className="small muted grow"># project, @ label, p1 to p4 priority</span>
          <Attach onFiles={pictures.take} />
        </div>
      </form>
      {lost && (
        <Warning>I couldn&apos;t save &quot;{lost}&quot; on this device. Try again.</Warning>
      )}
      {pictures.refused && <Warning>{pictures.refused}</Warning>}
      {why && kept.length > 0 && (
        <p className="add-why small" role="status">
          <Icon name="warn" />
          <span className="grow">{WAITS[why]}</span>
        </p>
      )}
      <WaitingLine />
      <AddedList />
    </div>
  );
}
