// Today's place in the app: its address, and its tab, the first, so the app opens on it (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { TodayScreen } from "./today";

const todayRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/today",
  component: TodayScreen,
});

export const todayScreen = {
  entry: { label: "Today", to: "/today", icon: "sun", place: "tab", order: 10 },
  route: todayRoute,
} satisfies Screen;
