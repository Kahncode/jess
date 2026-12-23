// Automations' place in the app: its address and its entry in Jess's menu (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { AutomationsScreen } from "./automations";

const automationsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/automations",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Automations() {
    return <AutomationsScreen open={automationsRoute.useSearch().open} />;
  },
});

export const automationsScreen = {
  entry: { label: "Automations", to: "/automations", icon: "repeat", place: "menu", order: 20 },
  route: automationsRoute,
} satisfies Screen;
