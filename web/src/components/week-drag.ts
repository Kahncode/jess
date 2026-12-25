// Moving a block of the week's calendar (features §7): dragged by the mouse, pressed and dragged by a finger, or by the
// arrows. All three end in `shifted`, so they give the same time. Where it would go is only drawn; it is told once.

import {
  type KeyboardEvent,
  type PointerEvent,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from "react";

import { moved, type Range } from "@/lib/hours";

/** What a drag snaps to, and an arrow moves by, in minutes. */
export const MOVE_STEP = 15;
// How long a finger presses before the block follows it; until then, it scrolls
const HOLD_MS = 350;
// Keys pressed one after the other are one move
const KEYS_MS = 800;
// What a press may move by before it is a drag
const STILL_PX = 4;

/** A block's place on the days shown: the day, from 0, and its minutes since midnight. */
export interface Spot extends Range {
  day: number;
}

/** Moved by so many days and minutes, its length kept, within the days and the hours drawn. */
export function shifted(
  spot: Spot,
  by: { days: number; minutes: number },
  days: number,
  room: Range,
): Spot {
  const day = Math.max(0, Math.min(days - 1, spot.day + by.days));
  return { day, ...moved(spot, by.minutes, room, MOVE_STEP) };
}

export interface Moving {
  /** The block that moves, and where it would go. */
  id: string;
  spot: Spot;
}

export interface MoveOptions {
  /** The days' columns, in order. */
  columns: RefObject<(HTMLElement | null)[]>;
  days: number;
  /** The hours drawn, in minutes. */
  room: Range;
  scale: number;
  onMove: (id: string, day: number, from: number) => void;
}

interface Held {
  id: string;
  from: Spot;
  pointer: number;
  x: number;
  y: number;
  /** The top of its column then: the page may scroll under a drag. */
  top: number;
  /** Whether it follows the pointer: at once by the mouse, after a while by a finger. */
  ready: boolean;
}

const same = (a: Spot, b: Spot) => a.day === b.day && a.from === b.from;

type Draft = Moving & { was: Spot };

/** Once a finger holds a block, the page no longer scrolls under it. React's own listener can't refuse it. */
function useStillPage(held: RefObject<Held | null>) {
  useEffect(() => {
    const still = (event: TouchEvent) => {
      if (held.current?.ready && event.cancelable) event.preventDefault();
    };
    document.addEventListener("touchmove", still, { passive: false });
    return () => {
      document.removeEventListener("touchmove", still);
    };
  }, [held]);
}

/** The move under way: what is drawn, and its end, told once. */
function useDraft(onMove: MoveOptions["onMove"]) {
  const [moving, setMoving] = useState<Moving | null>(null);
  const latest = useRef<Draft | null>(null);
  const held = useRef<Held | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  // The press that ends a drag isn't one that opens the block
  const dragged = useRef(false);
  // A block moved by the keys is drawn in another column: it keeps the focus
  const focus = useRef<string | null>(null);

  const draw = (next: Draft | null) => {
    latest.current = next;
    setMoving(next);
  };
  const drop = () => {
    clearTimeout(timer.current);
    held.current = null;
    draw(null);
  };
  const end = () => {
    const last = latest.current;
    drop();
    if (last && !same(last.spot, last.was)) onMove(last.id, last.spot.day, last.spot.from);
  };
  const newest = useRef(end);
  useEffect(() => {
    newest.current = end;
    const id = focus.current;
    if (!id || moving) return;
    if (document.activeElement === document.body)
      document.querySelector<HTMLElement>(`[data-entry="${CSS.escape(id)}"]`)?.focus();
  });
  useEffect(
    () => () => {
      clearTimeout(timer.current);
    },
    [],
  );
  useStillPage(held);
  return { moving, latest, held, timer, dragged, focus, newest, draw, drop, end };
}

type DraftState = ReturnType<typeof useDraft>;

/** Where the days' columns are now: the page may scroll under a drag. */
const layout = (columns: MoveOptions["columns"]) => ({
  topOf: (day: number) => columns.current[day]?.getBoundingClientRect().top ?? 0,
  dayAt: (x: number) =>
    columns.current.findIndex((column) => {
      const box = column?.getBoundingClientRect();
      return box !== undefined && box.left <= x && x < box.right;
    }),
});

/** The press that may become a drag: at once by the mouse, after a while by a finger. */
function press(draft: DraftState, options: MoveOptions, id: string, spot: Spot) {
  const { held, timer, dragged, draw } = draft;
  return (event: PointerEvent<HTMLElement>) => {
    if (event.button !== 0 || held.current) return;
    dragged.current = false;
    const box = event.currentTarget;
    const { pointerId: pointer, clientX: x, clientY: y } = event;
    const ready = event.pointerType !== "touch";
    const top = layout(options.columns).topOf(spot.day);
    const hold: Held = { id, from: spot, pointer, x, y, top, ready };
    held.current = hold;
    if (ready) {
      // At once: a quick drag has left the block before its first move
      box.setPointerCapture(pointer);
      return;
    }
    timer.current = setTimeout(() => {
      hold.ready = true;
      dragged.current = true;
      box.setPointerCapture(pointer);
      draw({ id, spot, was: spot });
    }, HOLD_MS);
  };
}

function follow(draft: DraftState, { columns, days, room, scale }: MoveOptions, id: string) {
  const { held, latest, dragged, draw, drop } = draft;
  return (event: PointerEvent<HTMLElement>) => {
    const hold = held.current;
    if (hold?.pointer !== event.pointerId) return;
    if (event.buttons === 0) {
      // Its release was never told: the block went from the page meanwhile
      drop();
      return;
    }
    if (hold.id !== id) return;
    const [across, down] = [event.clientX - hold.x, event.clientY - hold.y];
    if (!latest.current && Math.max(Math.abs(across), Math.abs(down)) < STILL_PX) return;
    if (!hold.ready) {
      // It moved before the hold was over: it scrolls, or swipes
      drop();
      return;
    }
    dragged.current = true;
    const { topOf, dayAt } = layout(columns);
    const minutes = ((down - (topOf(hold.from.day) - hold.top)) / scale) * 60;
    const over = dayAt(event.clientX);
    const by = { days: over === -1 ? 0 : over - hold.from.day, minutes };
    draw({ id, spot: shifted(hold.from, by, days, room), was: hold.from });
  };
}

function keyed(draft: DraftState, { days, room }: MoveOptions, id: string, spot: Spot) {
  const { held, latest, timer, dragged, focus, newest, draw, drop } = draft;
  return (event: KeyboardEvent<HTMLElement>) => {
    dragged.current = false;
    if (event.key === "Escape" && latest.current) {
      event.stopPropagation();
      drop();
      return;
    }
    const by = KEYS[event.key];
    if (!by || event.ctrlKey || event.altKey || event.metaKey || held.current) return;
    event.preventDefault();
    clearTimeout(timer.current);
    focus.current = id;
    const now = latest.current?.id === id ? latest.current : { id, spot, was: spot };
    draw({ ...now, spot: shifted(now.spot, by, days, room) });
    timer.current = setTimeout(() => {
      newest.current();
    }, KEYS_MS);
  };
}

/** The drags and the keys of all the blocks of a calendar: one moves at a time. */
export function useWeekMoves(options: MoveOptions) {
  const draft = useDraft(options.onMove);
  const { moving, latest, held, dragged: draggedRef, focus, drop, end } = draft;
  const handlers = (id: string, spot: Spot) => ({
    onPointerDown: press(draft, options, id, spot),
    onPointerMove: follow(draft, options, id),
    onPointerUp: () => {
      if (held.current?.id === id) end();
    },
    onPointerCancel: drop,
    onKeyDown: keyed(draft, options, id, spot),
    onBlur: () => {
      focus.current = null;
      if (!held.current && latest.current?.id === id) end();
    },
    onContextMenu: (event: { preventDefault: () => void }) => {
      // A long press opens no menu over the drag
      if (held.current?.ready && draggedRef.current) event.preventDefault();
    },
    onTouchEnd: (event: { stopPropagation: () => void }) => {
      // A drag isn't a swipe to another day
      if (draggedRef.current) event.stopPropagation();
    },
  });
  return {
    moving,
    handlers,
    /** Whether this press ended a drag: asked once. Keys not told yet are, before it opens. */
    wasDragged: () => {
      const was = draggedRef.current;
      draggedRef.current = false;
      if (!was && latest.current) end();
      return was;
    },
  };
}

export type WeekMoving = ReturnType<typeof useWeekMoves>;

const KEYS: Record<string, { days: number; minutes: number } | undefined> = {
  ArrowUp: { days: 0, minutes: -MOVE_STEP },
  ArrowDown: { days: 0, minutes: MOVE_STEP },
  ArrowLeft: { days: -1, minutes: 0 },
  ArrowRight: { days: 1, minutes: 0 },
};
