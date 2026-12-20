// Activity's place in the app: its address and its entry in Jess's menu (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { ActivityScreen } from "@/routes/activity/activity";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const activityRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/activity",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Activity() {
    return <ActivityScreen open={activityRoute.useSearch().open} />;
  },
});

export const activityScreen = {
  entry: { label: "Activity", to: "/activity", icon: "history", place: "menu", order: 40 },
  route: activityRoute,
} satisfies Screen;
