// The routes of Settings: /settings, and /settings/<page id>. Not found while no page exists, so nothing links to them
// before (src/screens.ts, SETTINGS_PAGES).

import { createRoute, notFound, redirect } from "@tanstack/react-router";

import { forgetReturn, takeReturn } from "@/lib/leaving";
import { broughtBack, connectSearch, type ConnectSearch } from "@/routes/connect/search";
import { SETTINGS_PAGES } from "@/screens";
import { frameRoute } from "@/shell/frame-route";
import { SettingsFrame } from "@/shell/settings";

export const settingsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/settings",
  loader: () => {
    if (!SETTINGS_PAGES.length) notFound({ throw: true });
  },
  component: function SettingsList() {
    return <SettingsFrame pages={SETTINGS_PAGES} />;
  },
});

export const settingsPageRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/settings/$page",
  // Connections: the account or the secret open, whether its new value is asked for, and what a sign-in brought back
  validateSearch: (search: Record<string, unknown>): ConnectSearch & { replace?: boolean } => ({
    ...connectSearch(search),
    ...(search.replace === true && { replace: true }),
  }),
  beforeLoad: ({ search, preload }) => {
    if (preload) return;
    const brought = broughtBack(search);
    // Opened otherwise than by a provider: Settings uses the same words in its own addresses from here
    if (!brought) forgetReturn();
    const from = brought && takeReturn(brought);
    if (from) redirect({ href: from, replace: true, throw: true });
  },
  loader: ({ params }) => {
    if (!SETTINGS_PAGES.some((page) => page.id === params.page)) notFound({ throw: true });
  },
  component: function SettingsPageRoute() {
    const id = settingsPageRoute.useParams().page;
    return (
      <SettingsFrame pages={SETTINGS_PAGES} chosen={SETTINGS_PAGES.find((p) => p.id === id)} />
    );
  },
});
