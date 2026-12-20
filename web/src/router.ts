import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
  type RouterHistory,
} from "@tanstack/react-router";

import { AppRoot } from "@/routes/root";
import { HomePage } from "@/routes/home";
import { NotFoundPage } from "@/routes/not-found";

const rootRoute = createRootRoute({ component: AppRoot, notFoundComponent: NotFoundPage });

const homeRoute = createRoute({ getParentRoute: () => rootRoute, path: "/", component: HomePage });

// The component gallery, for reviews: in development only. A production build has `import.meta.env.DEV` false, so the
// route and its import are dropped and the gallery isn't in it (web/tests/build.test.ts).
const devRoutes = import.meta.env.DEV
  ? [
      createRoute({
        getParentRoute: () => rootRoute,
        path: "/gallery",
        component: lazyRouteComponent(() => import("@/gallery/gallery"), "GalleryPage"),
      }),
    ]
  : [];

const routeTree = rootRoute.addChildren([homeRoute, ...devRoutes]);

// The browser's history by default; tests pass a memory history
export function createAppRouter(history?: RouterHistory) {
  return createRouter({ routeTree, ...(history ? { history } : {}) });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
