// Chats' data (features §9b, daily-4-chats.js): the list, a chat with its messages, the models to pick from and the
// limits, all live.

import { infiniteQueryOptions } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Chat = Schemas["ChatView"];
export type Listed = Schemas["ChatListed"];
export type Message = Schemas["MessageView"];
export type Work = Schemas["ReplyWork"];
export type Changed = Schemas["ChangedTask"];
export type Model = Schemas["ModelView"];

// A chat's words, its cards, and what its turns changed or you undid
const TABLES = ["chats", "decisions", "change_sets"];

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

export const modelsQuery = liveQuery({
  queryKey: ["models"],
  queryFn: async () => dataOf(await api.GET("/api/models")),
  tables: ["model_prices"],
});

export const choicesQuery = liveQuery({
  queryKey: ["model-choices"],
  queryFn: async () => dataOf(await api.GET("/api/models/roles")),
  tables: ["model_choices", "change_sets"],
});

export const limitsQuery = liveQuery({
  queryKey: ["limits"],
  queryFn: async () => dataOf(await api.GET("/api/costs/limits")),
  tables: ["allowances", "cost_entries", "change_sets"],
});

/** The model conversations use when a chat has none of its own; null: none is set. */
export function usualModel(choices: Schemas["ChoicesView"] | undefined): string | null {
  return choices?.roles.find(({ role }) => role === "chat")?.own ?? choices?.main ?? null;
}

/** What is said, and what waits: written while Jess replies, and not read yet (D102). */
export function sortOut({ messages, replying }: Pick<Chat, "messages" | "replying">) {
  const said = messages.filter((message) => !message.waits);
  // Until this reply read something, what waits is what it is about to answer
  const steers = replying !== null && said.at(-1)?.author === "you";
  return steers
    ? { said, waiting: messages.filter((message) => message.waits) }
    : { said: messages, waiting: [] };
}

/** What a chat cost so far, in dollars. */
export function costOf(messages: readonly Message[]): number {
  return messages.reduce((sum, message) => sum + Number(message.work?.cost ?? 0), 0);
}
