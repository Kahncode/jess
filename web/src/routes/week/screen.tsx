// The Week's place in the app, `/week`: a tab (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { tripRoute } from "@/routes/trips/route";
import { parseSearch } from "./search";
import { WeekScreen } from "./week";

const weekRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/week",
  validateSearch: parseSearch,
  component: function Week() {
    return <WeekScreen search={weekRoute.useSearch()} />;
  },
});

export const weekScreen = {
  entry: { label: "Week", to: "/week", icon: "cal", place: "tab", order: 30 },
  route: weekRoute,
  more: [tripRoute],
} satisfies Screen;
