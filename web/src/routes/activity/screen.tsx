// Activity's place in the app: its address, its entry in Jess's menu (src/screens.ts), and Model and search costs.

import { createRoute } from "@tanstack/react-router";

import { ActivityScreen } from "@/routes/activity/activity";
import type { ActivitySearch } from "@/routes/activity/use-activity";
import { CostsScreen } from "@/routes/costs/costs";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const activityRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/activity",
  validateSearch: (search: Record<string, unknown>): ActivitySearch => ({
    ...(typeof search.open === "string" && { open: search.open }),
    ...(typeof search.agent === "string" && { agent: search.agent }),
  }),
  component: function Activity() {
    return <ActivityScreen {...activityRoute.useSearch()} />;
  },
});

const costsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/activity/costs",
  component: function Costs() {
    return <CostsScreen />;
  },
});

export const activityScreen = {
  entry: { label: "Activity", to: "/activity", icon: "history", place: "menu", order: 40 },
  route: activityRoute,
  more: [costsRoute],
} satisfies Screen;
