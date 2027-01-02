// Projects' place in the app: the list with an item open beside it, `/projects`, the same on a timeline,
// `/projects/timeline`, and the whole page of an item, `/projects/<id>`. A tab (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { WholePage } from "./page/whole";
import { ProjectsScreen } from "./projects";
import { parseSearch } from "./search";
import { parseSearch as parseTimeline } from "./timeline/search";
import { TimelineScreen } from "./timeline/timeline";

const projectsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/projects",
  validateSearch: parseSearch,
  component: function Projects() {
    return <ProjectsScreen search={projectsRoute.useSearch()} />;
  },
});

const timelineRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/projects/timeline",
  validateSearch: parseTimeline,
  component: function OnATimeline() {
    return <TimelineScreen search={timelineRoute.useSearch()} />;
  },
});

const itemRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/projects/$itemId",
  component: function Item() {
    return <WholePage itemId={itemRoute.useParams().itemId} />;
  },
});

export const projectsScreen = {
  entry: { label: "Projects", to: "/projects", icon: "folder", place: "tab", order: 40 },
  route: projectsRoute,
  more: [timelineRoute, itemRoute],
} satisfies Screen;
