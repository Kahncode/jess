// Chats' data (features §9b, daily-4-chats.js): the list, a chat with its messages, all live. The models and the
// limits are in src/routes/models/ and src/routes/costs/.

import { infiniteQueryOptions } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import type { Picked } from "@/routes/models/data";
import { liveQuery } from "@/shell/live";

export type Chat = Schemas["ChatView"];
export type Listed = Schemas["ChatListed"];
export type Message = Schemas["MessageView"];
export type Work = Schemas["ReplyWork"];
/** Work it handed to the background, not reported yet. */
export type Handed = Schemas["WorkView"];
export type Changed = Schemas["ChangedTask"];

// A chat's words, its cards, what its turns changed or you undid, and the time of the task you do together
const TABLES = ["chats", "decisions", "change_sets", "items", "blocks"];

export const chatsQuery = infiniteQueryOptions({
  queryKey: ["chats"],
  queryFn: async ({ pageParam }) =>
    dataOf(await api.GET("/api/chats", { params: { query: { offset: pageParam } } })),
  initialPageParam: 0,
  getNextPageParam: (page) => page.next_offset,
  meta: { tables: TABLES },
});

export const chatQuery = (id: string) =>
  liveQuery({
    queryKey: ["chat", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/chats/{chat_id}", { params: { path: { chat_id: id } } })),
    tables: TABLES,
  });

/** The first model conversations use when a chat has none of its own; null: none is set. */
export function usualModel(choices: Schemas["ChoicesView"] | undefined): Picked | null {
  return choices?.roles.find(({ role }) => role === "chat")?.own[0] ?? choices?.main[0] ?? null;
}

/** What is said, and what waits: written while Jess replies, and not read yet (D102). */
export function sortOut({ messages, replying }: Pick<Chat, "messages" | "replying">) {
  const said = messages.filter((message) => !message.waits);
  // Until this reply read something, what waits is what it is about to answer
  const steers = replying !== null && ["you", "agent"].includes(said.at(-1)?.author ?? "");
  return steers
    ? { said, waiting: messages.filter((message) => message.waits) }
    : { said: messages, waiting: [] };
}

/** What a chat cost so far, in dollars. */
export function costOf(messages: readonly Message[]): number {
  return messages.reduce((sum, message) => sum + Number(message.work?.cost ?? 0), 0);
}
