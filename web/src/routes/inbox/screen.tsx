// The Inbox's place in the app: its address, and its tab, the first, with how many cards wait (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { InboxScreen } from "@/routes/inbox/inbox";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const inboxRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/inbox",
  component: InboxScreen,
});

export const inboxScreen = {
  entry: { label: "Inbox", to: "/inbox", icon: "inbox", place: "tab", order: 20 },
  route: inboxRoute,
} satisfies Screen;
