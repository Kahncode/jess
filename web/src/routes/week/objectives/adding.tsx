// Adding an objective (plan-week-1-objectives.js): what you type is searched in your open tasks first, so nothing is
// written twice, then a new task. A combobox: the arrows move in the list, Enter takes the one marked, or adds a new one.

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, type SubmitEvent, useId, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { usePaused } from "@/routes/projects/places";
import { dueDay } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { useSpace } from "@/shell/space";
import { type Found, foundQuery } from "./data";
import type { Objectives } from "./use-objectives";

const NEW = "new";

/** The week added to; the weekly review has its own. */
export interface AddingTo extends Pick<Objectives, "first" | "called" | "writes"> {
  moves: Pick<Objectives["moves"], "open">;
}

/** What the field holds and finds, and choosing one or adding it: the field empties at once, ready for the next. */
function useAdding(week: AddingTo) {
  const [typed, setTyped] = useState("");
  const [shut, setShut] = useState(false);
  const [marked, setMarked] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const chosenSpace = useSpace();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const title = typed.trim();
  const q = usePaused(title);
  const { data } = useQuery({
    ...foundQuery(week.first, q),
    enabled: q !== "",
    placeholderData: keepPreviousData,
  });
  const found = title && q ? (data ?? []) : [];
  const type = (value: string) => {
    setTyped(value);
    setMarked(null);
    setShut(false);
  };
  const send = (name: string, write: Promise<unknown>) => {
    type("");
    setFailed(null);
    write.catch(() => {
      setFailed(name);
    });
  };
  const pick = (one: Found) => {
    if (one.chosen) {
      type("");
      week.moves.open(one.id);
    } else send(one.title, week.writes.choose(one));
  };
  const add = () => {
    const space = chosenSpace ?? spaces[0]?.id;
    if (title && space) send(title, week.writes.add(title, space));
  };
  const take = (key: string | null) => {
    const one = found.find((each) => each.id === key);
    if (one) pick(one);
    else add();
  };
  const open = title !== "" && !shut;
  return { typed, title, type, found, open, setShut, marked, setMarked, failed, take };
}

type Adding = ReturnType<typeof useAdding>;

function onKeys(event: KeyboardEvent, adding: Adding) {
  const { found, open, marked, setMarked, setShut } = adding;
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (event.key === "Escape" && open) {
    event.preventDefault();
    setMarked(null);
    setShut(true);
  } else if (step && adding.title) {
    event.preventDefault();
    setShut(false);
    const keys = [...found.map((one) => one.id), NEW];
    const at = marked === null ? (step === 1 ? -1 : keys.length) : keys.indexOf(marked);
    setMarked(keys[(at + step + keys.length) % keys.length] ?? null);
  }
}

function Matches({ id, adding }: { id: string; adding: Adding }) {
  const format = useFormat();
  const { found, marked, take, title } = adding;
  const option = (key: string) => ({
    id: `${id}-${key}`,
    role: "option",
    "aria-selected": key === marked,
    // The focus stays in the field
    onPointerDown: (event: React.PointerEvent) => {
      event.preventDefault();
    },
    onClick: () => {
      take(key);
    },
  });
  const noteOf = ({ parent, due, chosen }: Found) =>
    [chosen && "Already chosen", parent?.title, due && `due ${dueDay(format, due)}`]
      .filter(Boolean)
      .join(", ");
  return (
    <div className="p-matches" id={id} role="listbox" aria-label="Open tasks that match">
      {found.map((one) => {
        const note = noteOf(one);
        return (
          <div key={one.id} {...option(one.id)}>
            <Icon name={one.chosen ? "check" : "list"} />
            <span>
              {one.title}
              {note && <span className="small muted block first-letter:uppercase">{note}</span>}
            </span>
          </div>
        );
      })}
      <div {...option(NEW)}>
        <Icon name="plus" />
        <span>New task: &quot;{title}&quot;</span>
      </div>
    </div>
  );
}

export function AddObjective({ week }: { week: AddingTo }) {
  const adding = useAdding(week);
  const id = useId();
  const { typed, type, open, marked, setShut, failed, take } = adding;
  return (
    <form
      className="add p-addgoal"
      aria-label="Add an objective"
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        take(marked);
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setShut(true);
      }}
    >
      <div className="field">
        <input
          role="combobox"
          aria-label="Add an objective"
          aria-expanded={open}
          aria-controls={id}
          aria-autocomplete="list"
          aria-activedescendant={open && marked ? `${id}-${marked}` : undefined}
          autoComplete="off"
          maxLength={200}
          placeholder={`What for ${week.called}?`}
          value={typed}
          onFocus={() => {
            setShut(false);
          }}
          onChange={(event) => {
            type(event.target.value);
          }}
          onKeyDown={(event) => {
            onKeys(event, adding);
          }}
        />
      </div>
      <Button type="submit" action="add">
        Add
      </Button>
      {open && <Matches id={id} adding={adding} />}
      {failed && <Warning>I couldn&apos;t add &quot;{failed}&quot;. Try again.</Warning>}
    </form>
  );
}
