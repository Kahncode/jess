// A routine's parts in their order (jess-automations.js, "A routine"), each on or off, moved up or down with a button, and
// taken out; one with something to fill in has Edit, and a script or a skill Open. The button pressed keeps the focus as
// its part moves, and once it is gone the next part has it, so the keyboard can go on.

import { Link } from "@tanstack/react-router";
import { useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { ActionIcon, Icon } from "@/components/icon";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";

export interface ListedPart {
  id: string;
  name: string;
  note: string;
  /** There is something of it to change. */
  edits: boolean;
  /** Its page in the Brain. */
  page: string | null;
  on: boolean;
}

export interface PartListProps {
  parts: readonly ListedPart[];
  onMove: (id: string, by: -1 | 1) => void;
  /** Left out while one is being written. */
  onEdit?: ((id: string) => void) | undefined;
  /** Left out while one is being written. */
  onRemove?: ((id: string) => void) | undefined;
  onTurn: (id: string, on: boolean) => void;
}

const UP = -1;
const DOWN = 1;
const moveKey = (id: string, by: number) => `${id} ${String(by)}`;

/** Where the focus goes once the part `at` this place is gone: the next one's Remove, or adding a part. */
function focusAfter(list: HTMLElement | null, at: number) {
  const left = list?.querySelectorAll<HTMLButtonElement>("[data-remove]") ?? [];
  const add = document.querySelector<HTMLButtonElement>("[data-add-part] button");
  (left[Math.min(at, left.length - 1)] ?? add)?.focus();
}

/** Keeps the focus where it was pressed as the parts change: `list` holds the buttons, `onPress` is told of each press. */
function useFollowedFocus(parts: readonly ListedPart[]) {
  const list = useRef<HTMLDivElement>(null);
  const pressed = useRef<{ id: string; by: number } | { removed: string; at: number } | null>(null);
  const order = parts.map(({ id }) => id).join();
  useEffect(() => {
    const was = pressed.current;
    if (!was) return;
    if ("removed" in was) {
      if (order.split(",").includes(was.removed)) return;
      pressed.current = null;
      focusAfter(list.current, was.at);
      return;
    }
    pressed.current = null;
    const button = (by: number) =>
      list.current?.querySelector<HTMLButtonElement>(`[data-move="${moveKey(was.id, by)}"]`);
    // At the end of the list it can only go back
    const next = [button(was.by), button(-was.by)].find((each) => each && !each.disabled);
    next?.focus();
  }, [order]);
  const onPress = (id: string, by: number) => {
    pressed.current = { id, by };
  };
  const onRemoved = (removed: string) => {
    pressed.current = { removed, at: parts.findIndex(({ id }) => id === removed) };
  };
  return { list, onPress, onRemoved };
}

interface ArrowProps {
  part: ListedPart;
  by: -1 | 1;
  /** At that end of the list already. */
  stuck: boolean;
  onMove: PartListProps["onMove"];
}

function Arrow({ part: { id, name }, by, stuck, onMove }: ArrowProps) {
  return (
    <button
      type="button"
      className="btn sm square"
      data-move={moveKey(id, by)}
      aria-label={`Move ${name} ${by === UP ? "up" : "down"}`}
      disabled={stuck}
      onClick={() => {
        onMove(id, by);
      }}
    >
      <span className={by === UP ? "grid rotate-180" : "grid"}>
        <Icon name="down" />
      </span>
    </button>
  );
}

/** What opens it: its page, or what it is given. */
function Opens({ part, onEdit }: { part: ListedPart } & Pick<PartListProps, "onEdit">) {
  return (
    <>
      {part.page && (
        <Link
          className="btn sm"
          to="/brain"
          search={{ open: part.page }}
          aria-label={`Open ${part.name}`}
        >
          <ActionIcon action="show" />
          Open
        </Link>
      )}
      {part.edits && onEdit && (
        <Button
          action="edit"
          small
          aria-label={`Edit ${part.name}`}
          onClick={() => {
            onEdit(part.id);
          }}
        >
          Edit
        </Button>
      )}
    </>
  );
}

export function PartList({ parts, onMove, onEdit, onRemove, onTurn }: PartListProps) {
  const { list, onPress, onRemoved } = useFollowedFocus(parts);
  const move: PartListProps["onMove"] = (id, by) => {
    onPress(id, by);
    onMove(id, by);
  };
  return (
    <div ref={list}>
      <Lines>
        {parts.map((part, i) => (
          <Line
            key={part.id}
            wrap
            main={part.name}
            note={part.note}
            end={
              <>
                <Opens part={part} onEdit={onEdit} />
                <Arrow part={part} by={UP} stuck={i === 0} onMove={move} />
                <Arrow part={part} by={DOWN} stuck={i === parts.length - 1} onMove={move} />
                <Switch
                  label={part.name}
                  on={part.on}
                  onChange={(on) => {
                    onTurn(part.id, on);
                  }}
                />
                {onRemove && (
                  <Button
                    action="delete"
                    small
                    square
                    data-remove
                    aria-label={`Remove ${part.name}`}
                    onClick={() => {
                      onRemoved(part.id);
                      onRemove(part.id);
                    }}
                  />
                )}
              </>
            }
          />
        ))}
      </Lines>
    </div>
  );
}
