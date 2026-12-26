// What screens use of the undo line (UndoProvider, shell/undo.tsx): `useWrite` sends a write and shows what it did,
// `useUndo` undoes a change by its Activity entry.

import { createContext, useContext } from "react";

import type { WriteHeaders } from "@/lib/api";

export interface Written {
  change_set_id: string | null;
  summary?: string | null;
}
export type Call<T> = (init: {
  headers: WriteHeaders;
}) => Promise<{ data?: T; error?: unknown; response: Response }>;

/** What a change that can be undone says on the line. */
export interface Said {
  text: string;
  /** A sentence after it. */
  after?: string | undefined;
  changeSetId: string;
  /** What leaves Jess waits until then, in ms since the epoch: the line counts down to it. */
  heldUntil?: number | undefined;
  /** Runs once Undo took it back. */
  onUndone?: (() => void) | undefined;
}

export interface UndoApi {
  /** `said`: the line's words, from what came back; the change's summary otherwise. */
  write: <T extends Written>(call: Call<T>, said?: (written: T) => string) => Promise<T>;
  undo: (changeSetId: string) => Promise<boolean>;
  /** Show a line of what just happened, with Undo when `onUndo` is given. */
  say: (text: string, onUndo?: () => void) => void;
  /** Show what a change did, with its Undo, also after a reload while it can still be taken back from there. */
  done: (said: Said) => void;
}

export const UndoContext = createContext<UndoApi | null>(null);
// Where a screen wants the line, such as the Inbox's foot: a ref callback
export const UndoSlotContext = createContext<(element: HTMLElement | null) => void>(
  () => undefined,
);

function useUndoApi(): UndoApi {
  const value = useContext(UndoContext);
  if (!value) throw new Error("useWrite and useUndo need the UndoProvider of the app's frame");
  return value;
}

/** Send a write: its line shows what it did, with Undo. Throws an ApiError when refused. */
export function useWrite() {
  return useUndoApi().write;
}

/** Undo a change by its Activity entry: the line says what happened. False when it was refused. */
export function useUndo() {
  return useUndoApi().undo;
}

/** Show a line of what just happened, with Undo when `onUndo` is given. */
export function useSay() {
  return useUndoApi().say;
}

/** Show what a change did, with Undo by its Activity entry. */
export function useDone() {
  return useUndoApi().done;
}

/** A ref for the element the line shows in while it is mounted, in place of the bottom of the window. */
export function useUndoSlot() {
  return useContext(UndoSlotContext);
}
