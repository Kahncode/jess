import type { QueryClient } from "@tanstack/react-query";
import {
  createRoute,
  createRouter,
  lazyRouteComponent,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import { createElement } from "react";

import { connectSearch, type ConnectSearch } from "@/routes/connect/search";
import { personRoute } from "@/routes/people/route";
import { onboardingQuery } from "@/routes/setup/progress";
import { OpenStep, SetupPlace, WizardStep } from "@/routes/setup/wizard";
import { SignInPage } from "@/routes/sign-in";
import { NAVIGATION, SCREENS } from "@/screens";
import { AppFrame } from "@/shell/frame";
import { frameRoute, rootRoute, SETUP_SIGN_IN, SIGN_IN } from "@/shell/frame-route";
import { settingsPageRoute, settingsRoute } from "@/shell/settings-routes";

export type { RouterContext } from "@/shell/frame-route";

frameRoute.update({ component: AppFrame });

// The app opens on its first tab, else the first screen of Jess's menu; before you finished the onboarding, on its step
// where you stopped. When Jess can't be reached, the app opens as it is.
const homeRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/",
  beforeLoad: async ({ context }) => {
    const progress = await context.queryClient
      .query({ ...onboardingQuery, networkMode: "always" })
      .catch(() => null);
    redirect({ to: progress && !progress.finished_at ? "/setup" : NAVIGATION.home, throw: true });
  },
});

// The onboarding (features §4b): its first step without a session, the others in the frame, bare
const setupSignInRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: SETUP_SIGN_IN,
  component: OpenStep,
});

const setupRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/setup",
  component: SetupPlace,
});

const setupStepRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/setup/$step",
  // Calendar: the account being connected in it
  validateSearch: (search: Record<string, unknown>): ConnectSearch & { then?: string } => ({
    ...connectSearch(search),
    ...(typeof search.then === "string" && { then: search.then }),
  }),
  component: function SetupStepPage() {
    const { step } = setupStepRoute.useParams();
    return createElement(WizardStep, { id: step, then: setupStepRoute.useSearch().then });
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

// Every screen's other addresses, each with its own type
type MoreRoute = Extract<(typeof SCREENS)[number], { more: unknown }>["more"][number];

const screenRoutes = [
  homeRoute,
  ...SCREENS.map((screen) => screen.route),
  ...SCREENS.flatMap((screen): MoreRoute[] => ("more" in screen ? screen.more : [])),
  personRoute,
  settingsRoute,
  settingsPageRoute,
  setupRoute,
  setupStepRoute,
];

const routeTree = rootRoute.addChildren([
  frameRoute.addChildren(screenRoutes),
  signInRoute,
  setupSignInRoute,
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
