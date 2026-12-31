// A routine's parts in their order (jess-automations.js, "A routine"), each on or off, moved up or down with a button, and
// yours with Edit. The button pressed keeps the focus as its part moves, so the keyboard can go on.

import { useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";

export interface ListedPart {
  id: string;
  name: string;
  note: string;
  own: boolean;
  on: boolean;
}

export interface PartListProps {
  parts: readonly ListedPart[];
  onMove: (id: string, by: -1 | 1) => void;
  /** Left out while one is being written. */
  onEdit?: ((id: string) => void) | undefined;
  onTurn: (id: string, on: boolean) => void;
}

const UP = -1;
const DOWN = 1;
const moveKey = (id: string, by: number) => `${id} ${String(by)}`;

/** Keeps the focus on the arrow pressed as its part moves: `list` holds the arrows, `onPress` is told of each press. */
function useFollowedFocus(parts: readonly ListedPart[]) {
  const list = useRef<HTMLDivElement>(null);
  const pressed = useRef<{ id: string; by: number } | null>(null);
  const order = parts.map(({ id }) => id).join();
  useEffect(() => {
    const was = pressed.current;
    pressed.current = null;
    if (!was) return;
    const button = (by: number) =>
      list.current?.querySelector<HTMLButtonElement>(`[data-move="${moveKey(was.id, by)}"]`);
    // At the end of the list it can only go back
    const next = [button(was.by), button(-was.by)].find((each) => each && !each.disabled);
    next?.focus();
  }, [order]);
  const onPress = (id: string, by: number) => {
    pressed.current = { id, by };
  };
  return { list, onPress };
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

export function PartList({ parts, onMove, onEdit, onTurn }: PartListProps) {
  const { list, onPress } = useFollowedFocus(parts);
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
                {part.own && onEdit && (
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
                <Arrow part={part} by={UP} stuck={i === 0} onMove={move} />
                <Arrow part={part} by={DOWN} stuck={i === parts.length - 1} onMove={move} />
                <Switch
                  label={part.name}
                  on={part.on}
                  onChange={(on) => {
                    onTurn(part.id, on);
                  }}
                />
              </>
            }
          />
        ))}
      </Lines>
    </div>
  );
}
