// The routes every screen hangs from: the root, which needs a session but to sign in, and the app's frame. A screen's route is a child
// of `frameRoute` (src/screens.ts); the router gives the frame its component (router.ts), so this module imports no
// screen and none imports it in a loop.

import type { QueryClient } from "@tanstack/react-query";
import { createRootRouteWithContext, createRoute, redirect } from "@tanstack/react-router";

import { fetchFresh, fetchSignedIn, SESSION_QUERY_KEY, sessionEnded } from "@/lib/session";
import { NotFoundPage } from "@/routes/not-found";
import { AppRoot } from "@/routes/root";

export interface RouterContext {
  queryClient: QueryClient;
}

export const SIGN_IN = "/sign-in";
// The onboarding's first step, with the setup code, on a fresh Jess
export const SETUP_SIGN_IN = "/setup/sign-in";

// Open without a session: signing in, and the gallery of invented data in development
const OPEN = new Set([SIGN_IN, SETUP_SIGN_IN, ...(import.meta.env.DEV ? ["/gallery"] : [])]);

export const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: AppRoot,
  notFoundComponent: NotFoundPage,
  // Anyone without a session signs in first, then goes on to the address asked for: on a fresh Jess, with the setup
  // code, as the onboarding's first step
  beforeLoad: async ({ context, location }) => {
    if (OPEN.has(location.pathname)) return;
    // Asked once; signing in, and later signing out, write the answer
    const signedIn = await context.queryClient.query({
      queryKey: SESSION_QUERY_KEY,
      queryFn: fetchSignedIn,
      staleTime: "static",
      // Also offline: the app then opens as it is
      networkMode: "always",
    });
    if (signedIn) return;
    await sessionEnded(context.queryClient);
    if (await fetchFresh()) redirect({ to: SETUP_SIGN_IN, throw: true });
    redirect({ to: SIGN_IN, search: { next: location.href }, throw: true });
  },
});

// Every screen, in the app's frame
export const frameRoute = createRoute({ getParentRoute: () => rootRoute, id: "frame" });
