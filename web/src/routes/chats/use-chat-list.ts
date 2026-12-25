import { useInfiniteQuery } from "@tanstack/react-query";

import { chatsQuery } from "./data";

/** The chats read so far, in the list's order. */
export function useChatList() {
  const query = useInfiniteQuery(chatsQuery);
  // One written in between two pages is in both
  const chats = [
    ...new Map(query.data?.pages.flatMap((page) => page.chats).map((each) => [each.id, each])),
  ].map(([, chat]) => chat);
  return { query, chats };
}
