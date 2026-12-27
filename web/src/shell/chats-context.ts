// What the Jess bar, the chats and the setup guides share (ChatsProvider, shell/chats.tsx): saying something to Jess,
// and what it held back or took out because it looks like a key (features §18b, D96). Kept in memory only, and
// forgotten with the frame: a key is in no address, no query and no storage.

import { createContext, useContext, useEffect } from "react";

import type { Schemas } from "@/api/client";

export type GuideContext = Schemas["GuideContext"];

/** Where something is said: in a chat, or in one it starts, on an item, a guide or a page of the Brain. */
export interface Place {
  /** null: a new chat. */
  chatId: string | null;
  itemIds?: string[] | undefined;
  guide?: GuideContext | undefined;
  /** The page of the Brain it is about, by its path. */
  page?: string | undefined;
}

/** The same chat, or the same place to start one. */
export const samePlace = (one: Place, other: Place) =>
  one.chatId === other.chatId && one.guide?.id === other.guide?.id && one.page === other.page;

/** A message that may hold a key: Jess hasn't it. */
export interface HeldBack {
  place: Place;
  text: string;
  pictures: readonly File[];
}

/** A key taken out of a message, which only this app still has. */
export interface CaughtKey {
  id: string;
  chatId: string;
  /** What it opens: "OpenRouter". */
  name: string;
  value: string;
}

/** What came of saying something: the chat it is in; or it is held back; or why it couldn't go. */
export type Said = { chatId: string } | { held: true } | { refused: string };

export interface Chats {
  /**
   * `key`: the idempotency key of a message that may have been sent already. `pictures`: of what you see, which Jess
   * reads as someone else's words.
   */
  say: (
    place: Place,
    text: string,
    sendAnyway?: boolean,
    key?: string,
    pictures?: readonly File[],
  ) => Promise<Said>;
  held: readonly HeldBack[];
  /** It was sent anyway, or goes back to its field. */
  release: (held: HeldBack) => void;
  caught: readonly CaughtKey[];
  /** Saved or discarded: nothing has it any more here. */
  forgetKey: (id: string) => void;
  /** The task or project on screen, which a chat started now is about. */
  onScreen: () => string | null;
  /** An item comes on screen; returns what takes it off. */
  show: (itemId: string) => () => void;
}

export const ChatsContext = createContext<Chats | null>(null);

export function useChats(): Chats {
  const value = useContext(ChatsContext);
  if (!value) throw new Error("useChats needs the ChatsProvider of the app's frame");
  return value;
}

/** The screen shows this task or project: a chat started from the Jess bar is about it. null: none. */
export function useItemOnScreen(itemId: string | null | undefined) {
  const show = useContext(ChatsContext)?.show;
  useEffect(() => (itemId && show ? show(itemId) : undefined), [itemId, show]);
}
