// Projects' place in the app: the list with an item open beside it, `/projects`, and the whole page of an item,
// `/projects/<id>`. A tab (src/screens.ts).

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";
import { WholePage } from "./page/whole";
import { ProjectsScreen } from "./projects";
import { parseSearch } from "./search";

const projectsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/projects",
  validateSearch: parseSearch,
  component: function Projects() {
    return <ProjectsScreen search={projectsRoute.useSearch()} />;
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
  more: [itemRoute],
} satisfies Screen;
