// The Inbox's place in the app: its address, and its tab, with how many cards wait (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { InboxScreen } from "@/routes/inbox/inbox";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const inboxRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/inbox",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Inbox() {
    return <InboxScreen open={inboxRoute.useSearch().open} />;
  },
});

export const inboxScreen = {
  entry: { label: "Inbox", to: "/inbox", icon: "inbox", place: "tab", order: 20 },
  route: inboxRoute,
} satisfies Screen;
