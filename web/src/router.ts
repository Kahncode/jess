import type { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  lazyRouteComponent,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import { createElement } from "react";

import { fetchSignedIn, SESSION_QUERY_KEY } from "@/lib/session";
import { HomePage } from "@/routes/home";
import { NotFoundPage } from "@/routes/not-found";
import { AppRoot } from "@/routes/root";
import { SignInPage } from "@/routes/sign-in";

export interface RouterContext {
  queryClient: QueryClient;
}

const SIGN_IN = "/sign-in";
// Open without a session: signing in, and the gallery of invented data in development
const OPEN = new Set([SIGN_IN, ...(import.meta.env.DEV ? ["/gallery"] : [])]);

const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: AppRoot,
  notFoundComponent: NotFoundPage,
  // Anyone without a session signs in first, then goes on to the address asked for
  beforeLoad: async ({ context, location }) => {
    if (OPEN.has(location.pathname)) return;
    // Asked once; signing in, and later signing out, write the answer
    const signedIn = await context.queryClient.query({
      queryKey: SESSION_QUERY_KEY,
      queryFn: fetchSignedIn,
      staleTime: "static",
    });
    if (!signedIn) redirect({ to: SIGN_IN, search: { next: location.href }, throw: true });
  },
});

const homeRoute = createRoute({ getParentRoute: () => rootRoute, path: "/", component: HomePage });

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

const routeTree = rootRoute.addChildren([homeRoute, signInRoute, ...devRoutes]);

// The browser's history by default; tests pass a memory history
export function createAppRouter(queryClient: QueryClient, history?: RouterHistory) {
  return createRouter({ routeTree, context: { queryClient }, ...(history ? { history } : {}) });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
