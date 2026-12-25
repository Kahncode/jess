import { useState } from "react";

import { circleNext, drawDone, rubOut, scribbleOut, writeIn } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

/** Open, done (ticked and struck), or dropped (scribbled out, then gone). */
export type ItemState = "open" | "done" | "dropped";

export interface Item {
  id: string;
  /** Its time or "Later", already formatted. */
  time: string;
  name: string;
  note?: string | undefined;
  /** How long it takes, already formatted. */
  length?: string | undefined;
  state: ItemState;
}

export interface ItemRowProps {
  item: Item;
  /** True for an item added while the list was showing: it is written in. */
  added?: boolean | undefined;
  /** Left out: it can only be read, as a copy seen offline. */
  onToggle?: ((id: string) => void) | undefined;
  /** Once a dropped item has been scribbled out and its gap closed. */
  onGone?: ((id: string) => void) | undefined;
}

/** An item: checkbox, time, name and note, duration. Ticking it draws at once and never moves it. */
export function ItemRow({ item, added, onToggle, onGone }: ItemRowProps) {
  const { ref } = useDrawn<HTMLDivElement, ItemState>(item.state, (marks, row, was) => {
    if (was === undefined && added) writeIn(marks, row);
    if (item.state === "done" && was !== "done") drawDone(marks, row);
    else if (item.state === "open" && was === "done") rubOut(marks, row);
    else if (item.state === "dropped" && was !== undefined) {
      void scribbleOut(marks, row).then(() => onGone?.(item.id));
    }
  });
  return (
    <div ref={ref} className="item" role="listitem" data-state={item.state}>
      <button
        type="button"
        className="check"
        aria-pressed={item.state === "done"}
        aria-label={`Done: ${item.name}`}
        disabled={!onToggle || item.state === "dropped"}
        onClick={() => {
          onToggle?.(item.id);
        }}
      />
      <span className="num muted">
        <span className="time">{item.time}</span>
      </span>
      <span>
        <span className="name">{item.name}</span>
        {item.note && (
          <>
            <br />
            <span className="small muted">{item.note}</span>
          </>
        )}
      </span>
      <span className="small muted num">{item.length}</span>
    </div>
  );
}

export interface ItemListProps {
  items: Item[];
  /** Circle the time of the next open item. */
  nextUp?: boolean | undefined;
  label: string;
  onToggle: (id: string) => void;
  onGone?: ((id: string) => void) | undefined;
}

/** A list of items. The next open item's time is circled; an item added later is written in. */
export function ItemList({ items, nextUp, label, onToggle, onGone }: ItemListProps) {
  const [first] = useState(() => new Set(items.map((item) => item.id)));
  const states = items.map((item) => item.state).join();
  const { ref } = useDrawn<HTMLDivElement, string>(states, (marks, list) => {
    if (nextUp) circleNext(marks, list);
  });
  return (
    <div ref={ref} className="items" role="list" aria-label={label}>
      {items.map((item) => (
        <ItemRow
          key={item.id}
          item={item}
          added={!first.has(item.id)}
          onToggle={onToggle}
          onGone={onGone}
        />
      ))}
    </div>
  );
}

/** Travel between two items: hatched. */
export function Travel({ time, text }: { time: string; text: string }) {
  return (
    <div className="travel hatch small">
      <span className="num">{time}</span>
      <span>{text}</span>
    </div>
  );
}
