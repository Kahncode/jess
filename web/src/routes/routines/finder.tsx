// Finding the task or the event a routine starts on: what you type is searched by title, and the one picked takes the
// field's place, with Change it.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Line, Lines } from "@/components/surfaces";

export interface Findable {
  id: string;
  title: string;
  note?: string | undefined;
}

const SHOWN = 6;

export function Finder({
  label,
  all,
  picked,
  onPick,
}: {
  /** "Which task". */
  label: string;
  /** undefined while they are read. */
  all: readonly Findable[] | undefined;
  /** Its id; empty while none is. */
  picked: string;
  onPick: (id: string) => void;
}) {
  const [typed, setTyped] = useState("");
  // Whether the focus follows: only after a press here
  const [pressed, setPressed] = useState(false);
  const pick = (id: string) => {
    setPressed(true);
    setTyped("");
    onPick(id);
  };
  if (picked) {
    const title = all?.find(({ id }) => id === picked)?.title;
    return (
      <Lines>
        <Line
          main={title ?? "The one it has now"}
          note={label}
          end={
            <Button
              action="edit"
              small
              autoFocus={pressed}
              onClick={() => {
                pick("");
              }}
            >
              Change it
            </Button>
          }
        />
      </Lines>
    );
  }
  const words = typed.trim().toLocaleLowerCase();
  const found = (all ?? []).filter(({ title }) => title.toLocaleLowerCase().includes(words));
  return (
    <div className="grid gap-2">
      <Field
        label={label}
        placeholder="Type a part of its name"
        autoComplete="off"
        autoFocus={pressed}
        value={typed}
        onChange={(event) => {
          setTyped(event.target.value);
        }}
        onKeyDown={(event) => {
          // It would save the form around it
          if (event.key === "Enter") event.preventDefault();
        }}
      />
      <div role="group" aria-label={`${label}: what matches`}>
        <Lines>
          {found.slice(0, SHOWN).map(({ id, title, note }) => (
            <button
              key={id}
              type="button"
              className="line link-line"
              onClick={() => {
                pick(id);
              }}
            >
              <span>
                {title}
                {note && <span className="small muted block">{note}</span>}
              </span>
            </button>
          ))}
        </Lines>
      </div>
      {all && !found.length && <p className="small muted">Nothing has that name.</p>}
      {found.length > SHOWN && (
        <p className="small muted">{found.length - SHOWN} more. Type more of the name.</p>
      )}
    </div>
  );
}
