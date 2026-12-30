// The weekly review's address, /review: it has no tab, as its card in the Inbox opens it.

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import { ReviewScreen } from "./review";

export const reviewRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/review",
  component: ReviewScreen,
});
