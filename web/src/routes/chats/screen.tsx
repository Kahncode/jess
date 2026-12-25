// Chats' place in the app: its address, and its entry in Jess's menu (src/screens.ts). `open`: a chat, or `new`.

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { ChatsScreen } from "./chats";

const chatsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/chats",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Chats() {
    return <ChatsScreen open={chatsRoute.useSearch().open} />;
  },
});

export const chatsScreen = {
  entry: { label: "Chats", to: "/chats", icon: "chat", place: "menu", order: 10 },
  route: chatsRoute,
} satisfies Screen;
