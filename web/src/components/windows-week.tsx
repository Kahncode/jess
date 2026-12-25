// The windows editor's week (jess-1-windows.js): your windows drawn on seven days, or on one on a phone. Drag a window
// to move it, or its lower edge to make it longer; from the keyboard, the arrows do the same. What changed is told once,
// when the drag or the keys end.

import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";

import { arrange, moved, type Place, type Range, resized, STEP } from "@/lib/hours";

/** How a window looks: plain, the accent's, or dashed. Its name always says which it is. */
export type WindowLook = "plain" | "accent" | "dashed";

export interface WindowBlock extends Range {
  /** The same while it is moved, so it keeps the focus. */
  id: string;
  name: string;
  look: WindowLook;
  /** How far it can go that day. */
  room: Range;
}

export interface WindowsDay {
  day: number;
  /** "Mon". */
  name: string;
  /** "Monday", for a screen reader. */
  label: string;
  blocks: WindowBlock[];
}

interface Editing {
  /** "09:00 to 18:00". */
  times: (range: Range) => string;
  /** The window whose details are open. */
  open?: string | undefined;
  onOpen: (id: string) => void;
  onChange: (id: string, range: Range) => void;
  onRemove: (id: string) => void;
}

export interface WindowsWeekProps extends Editing {
  /** Seven, or one on a phone. */
  days: WindowsDay[];
  /** The hours drawn, in minutes. */
  shown: Range;
  /** The label of an hour: "10:00". */
  hour: (hour: number) => string;
}

const HOUR_PX = 26;
// The lower edge, which resizes; the least height for a name with its times, and for a name at its usual size
const EDGE_PX = 12;
const TIMES_PX = 44;
const NAME_PX = 24;
// Keys pressed one after the other are one change
const KEYS_MS = 800;
// What a press may move by before it is a drag
const STILL_PX = 4;

const pixels = (minutes: number) => (minutes / 60) * HOUR_PX;
const px = (value: number) => `${String(value)}px`;
const same = (a: Range, b: Range) => a.from === b.from && a.to === b.to;

interface Held {
  at: number;
  resizes: boolean;
  dragged: boolean;
}

/** A window held by the mouse or a finger. */
function useDrag(block: WindowBlock, draw: (range: Range | null) => void, end: () => void) {
  const held = useRef<Held | null>(null);
  // The press that ends a drag isn't one that opens the window
  const dragged = useRef(false);
  return {
    /** Whether this press ended a drag: asked once. */
    wasDragged: () => {
      const was = dragged.current;
      dragged.current = false;
      return was;
    },
    handlers: {
      onPointerDown: (event: PointerEvent<HTMLButtonElement>) => {
        if (event.button !== 0) return;
        const box = event.currentTarget;
        box.setPointerCapture(event.pointerId);
        const { bottom, height } = box.getBoundingClientRect();
        // A short one keeps a part to move it by
        const resizes = event.clientY > bottom - Math.min(EDGE_PX, height / 3);
        held.current = { at: event.clientY, resizes, dragged: false };
        dragged.current = false;
      },
      onPointerMove: (event: PointerEvent<HTMLButtonElement>) => {
        const hold = held.current;
        if (!hold) return;
        const by = event.clientY - hold.at;
        hold.dragged ||= Math.abs(by) >= STILL_PX;
        if (!hold.dragged) return;
        dragged.current = true;
        draw((hold.resizes ? resized : moved)(block, (by / HOUR_PX) * 60, block.room));
      },
      onPointerUp: () => {
        held.current = null;
        if (dragged.current) end();
      },
      onPointerCancel: () => {
        held.current = null;
        draw(null);
      },
    },
  };
}

/** Its range while it is moved, and what tells the change once it ends. */
function useDraft(block: WindowBlock, onChange: Editing["onChange"]) {
  const [draft, setDraft] = useState<Range | null>(null);
  // Read when a key or the pointer is let go, whatever was drawn since
  const latest = useRef<Range | null>(null);
  const pause = useRef<ReturnType<typeof setTimeout>>(undefined);
  const draw = (range: Range | null) => {
    clearTimeout(pause.current);
    latest.current = range;
    setDraft(range);
  };
  const end = () => {
    const range = latest.current;
    draw(null);
    if (range && !same(range, block)) onChange(block.id, range);
  };
  const newest = useRef(end);
  useEffect(() => {
    newest.current = end;
  });
  useEffect(
    () => () => {
      clearTimeout(pause.current);
    },
    [],
  );
  const endSoon = () => {
    pause.current = setTimeout(() => {
      newest.current();
    }, KEYS_MS);
  };
  return { range: draft ?? block, draw, end, endSoon };
}

type Draft = ReturnType<typeof useDraft>;

function useKeys(block: WindowBlock, draft: Draft, onRemove: (id: string) => void) {
  return (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "ArrowUp" || event.key === "ArrowDown") {
      event.preventDefault();
      const by = event.key === "ArrowUp" ? -STEP : STEP;
      draft.draw((event.shiftKey ? resized : moved)(draft.range, by, block.room));
      draft.endSoon();
    } else if (event.key === "Escape") draft.draw(null);
    else if (event.key === "Delete" || event.key === "Backspace") {
      event.preventDefault();
      draft.draw(null);
      onRemove(block.id);
    }
  };
}

interface BlockProps extends Editing {
  block: WindowBlock;
  place: Place;
  day: WindowsDay;
  start: number;
  help: string;
}

function styleOf(range: Range, place: Place, start: number): CSSProperties {
  const share = 100 / place.lanes;
  return {
    top: px(pixels(range.from - start)),
    height: px(pixels(range.to - range.from)),
    left: `calc(${String(share * place.lane)}% + ${px(3 + 9 * place.depth)})`,
    right: `calc(${String(share * (place.lanes - place.lane - 1))}% + 3px)`,
    zIndex: place.depth,
  };
}

function Block({ block, place, day, start, help, ...editing }: BlockProps) {
  const { times, open, onOpen, onChange, onRemove } = editing;
  const draft = useDraft(block, onChange);
  const { wasDragged, handlers } = useDrag(block, draft.draw, draft.end);
  const onKeyDown = useKeys(block, draft, onRemove);
  const height = pixels(draft.range.to - draft.range.from);
  const label = `${block.name}, ${day.label}, ${times(draft.range)}`;
  return (
    <button
      type="button"
      className="window"
      data-look={block.look}
      data-low={place.low ? true : undefined}
      data-lanes={place.lanes > 1 ? place.lanes : undefined}
      data-size={height < NAME_PX ? "tiny" : undefined}
      aria-label={label}
      aria-describedby={help}
      aria-expanded={open === block.id}
      title={`${block.name}, ${times(draft.range)}`}
      style={styleOf(draft.range, place, start)}
      {...handlers}
      onKeyDown={onKeyDown}
      onBlur={draft.end}
      onClick={() => {
        if (wasDragged()) return;
        draft.end();
        onOpen(block.id);
      }}
    >
      <span className="window-name">{block.name}</span>
      {height >= TIMES_PX && <span className="num">{times(draft.range)}</span>}
      {/* Its name changes with it, which isn't read out by itself */}
      <span className="sr-only" aria-live="polite">
        {draft.range === block ? "" : times(draft.range)}
      </span>
    </button>
  );
}

function Hours({ shown, hour }: Pick<WindowsWeekProps, "shown" | "hour">) {
  const labels = [];
  for (let at = shown.from / 60 + 2; at < shown.to / 60; at += 2) labels.push(at);
  return (
    <div className="windows-hours" aria-hidden="true">
      {labels.map((at) => (
        <span key={at} className="num" style={{ top: px(pixels(at * 60 - shown.from)) }}>
          {hour(at)}
        </span>
      ))}
    </div>
  );
}

export function WindowsWeek({ days, shown, hour, ...editing }: WindowsWeekProps) {
  const help = useId();
  const one = days.length === 1;
  return (
    <div className={one ? "windows one" : "windows"} role="group" aria-label="Your windows">
      {!one && (
        <>
          <b aria-hidden="true" />
          {days.map((day) => (
            <b key={day.day} aria-hidden="true">
              {day.name}
            </b>
          ))}
        </>
      )}
      <Hours shown={shown} hour={hour} />
      {days.map((day) => (
        <div
          key={day.day}
          className="windows-day"
          role="group"
          aria-label={day.label}
          style={{ height: px(pixels(shown.to - shown.from)) }}
        >
          {arrange(day.blocks).map(({ item, place }) => (
            <Block
              key={item.id}
              block={item}
              place={place}
              day={day}
              start={shown.from}
              help={help}
              {...editing}
            />
          ))}
        </div>
      ))}
      <span id={help} hidden>
        Up and down arrows move it, with Shift they change its end. Enter opens it. Delete removes
        it.
      </span>
    </div>
  );
}
