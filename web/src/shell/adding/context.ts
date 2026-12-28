// What the + and the panel share (AddingProvider, shell/adding/provider.tsx): what is on the device and why it waits,
// what was added since the app opened, the panel's view, and the recording under way.

import { createContext, useContext } from "react";

import type { Beside, KeptCapture } from "@/lib/captures-kept";
import type { Why } from "@/lib/captures-send";
import type { MicProblem, Recorder } from "@/lib/recorder";
import type { Pick } from "@/lib/shortcuts";

export type View =
  | { name: "typing" }
  | { name: "recording" }
  /** The mic is held down: letting go sends. */
  | { name: "holding" }
  | { name: "blocked"; problem: MicProblem }
  /** A recording to read before it goes. */
  | { name: "reading"; id: string }
  | { name: "waiting" };

/** Added since the app opened. */
export interface Added {
  id: string;
  /** Its text, its name, or what it is: "Picture". */
  name: string;
  kind: KeptCapture["kind"];
}

export interface Draft {
  text: string;
  picks: readonly Pick[];
  /** Some of it was pasted: it may be anyone's words, so it goes as outside material. */
  pasted: boolean;
}

export const EMPTY: Draft = { text: "", picks: [], pasted: false };

/** Where the text of a recording goes when it is said to a chat. */
export interface SaidIn {
  chatId: string | null;
  itemIds: string[];
}

export interface Adding {
  view: View | null;
  /** What had the focus gets it back when it closes. */
  show: (view: View | null) => void;
  /** What Jess hasn't yet, the oldest first, without the recording under way. */
  kept: readonly KeptCapture[];
  /** Why it hasn't. */
  why: Why | null;
  added: readonly Added[];
  /** What is typed and not added yet, kept while the panel is closed. */
  draft: Draft;
  setDraft: (change: (draft: Draft) => Draft) => void;
  /** Written on the device, then sent. Rejects when the device can't keep it. */
  addText: (text: string, source: "typed" | "pasted", beside: Beside) => Promise<void>;
  /** A picture to sort for what it shows, or a file of any other kind. Rejects as `addText` does. */
  addFile: (file: File) => Promise<void>;
  /** Try what waits now. */
  send: () => void;
  /** Delete one that Jess hasn't. */
  forget: (id: string) => void;
  /** List one as added since the app opened. */
  note: (added: Added) => void;
  recorder: Recorder | null;
  /** Start recording: for a chat, or to add. Does nothing while one is under way. */
  record: (chat: SaidIn | null) => void;
  finish: (how: "send" | "read" | "discard") => void;
  /** A finger went down on the mic: a tap starts, holding is as in WhatsApp. */
  hold: (event: Press, chat: SaidIn | null) => void;
  /** Send one that was cut, as it is. */
  resume: (id: string, readFirst: boolean) => void;
}

export interface Press {
  pointerId: number;
  clientX: number;
  clientY: number;
}

export const AddingContext = createContext<Adding | null>(null);

export function useAdding(): Adding {
  const value = useContext(AddingContext);
  if (!value) throw new Error("useAdding needs the AddingProvider of the app's frame");
  return value;
}
