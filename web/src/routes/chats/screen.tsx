// Chats' place in the app: its address, and its entry in Jess's menu (src/screens.ts). `open`: a chat, or `new`, on
// `page`, one of the Brain's, when there is one.

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { ChatsScreen } from "./chats";

const chatsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/chats",
  validateSearch: ({ open, page }: Record<string, unknown>): { open?: string; page?: string } => ({
    ...(typeof open === "string" && { open }),
    ...(typeof page === "string" && { page }),
  }),
  component: function Chats() {
    return <ChatsScreen {...chatsRoute.useSearch()} />;
  },
});

export const chatsScreen = {
  entry: { label: "Chats", to: "/chats", icon: "chat", place: "menu", order: 10 },
  route: chatsRoute,
} satisfies Screen;
