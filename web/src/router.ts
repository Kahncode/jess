import type { QueryClient } from "@tanstack/react-query";
import {
  createRoute,
  createRouter,
  lazyRouteComponent,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import { createElement } from "react";

import { SignInPage } from "@/routes/sign-in";
import { NAVIGATION, SCREENS } from "@/screens";
import { AppFrame } from "@/shell/frame";
import { frameRoute, rootRoute, SIGN_IN } from "@/shell/frame-route";
import { settingsPageRoute, settingsRoute } from "@/shell/settings-routes";

export type { RouterContext } from "@/shell/frame-route";

frameRoute.update({ component: AppFrame });

// The app opens on its first tab, else the first screen of Jess's menu
const homeRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/",
  beforeLoad: () => {
    redirect({ to: NAVIGATION.home, throw: true });
  },
});

const signInRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: SIGN_IN,
  validateSearch: (search: Record<string, unknown>): { next?: string } =>
    typeof search.next === "string" ? { next: search.next } : {},
  component: function SignIn() {
    return createElement(SignInPage, { next: signInRoute.useSearch().next });
  },
});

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

const screenRoutes = [
  homeRoute,
  ...SCREENS.map((screen) => screen.route),
  ...SCREENS.flatMap((screen) => ("more" in screen ? screen.more : [])),
  settingsRoute,
  settingsPageRoute,
];

const routeTree = rootRoute.addChildren([
  frameRoute.addChildren(screenRoutes),
  signInRoute,
  ...devRoutes,
]);

// The browser's history by default; tests pass a memory history
export function createAppRouter(queryClient: QueryClient, history?: RouterHistory) {
  return createRouter({ routeTree, context: { queryClient }, ...(history ? { history } : {}) });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
