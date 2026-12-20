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

export interface UndoApi {
  write: <T extends Written>(call: Call<T>) => Promise<T>;
  undo: (changeSetId: string) => Promise<void>;
}

export const UndoContext = createContext<UndoApi | null>(null);

function useUndoApi(): UndoApi {
  const value = useContext(UndoContext);
  if (!value) throw new Error("useWrite and useUndo need the UndoProvider of the app's frame");
  return value;
}

/** Send a write: its line shows what it did, with Undo. Throws an ApiError when refused. */
export function useWrite() {
  return useUndoApi().write;
}

/** Undo a change by its Activity entry: the line says what happened. */
export function useUndo() {
  return useUndoApi().undo;
}
