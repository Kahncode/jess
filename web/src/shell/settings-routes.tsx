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

/** What a page's address says beside its name: Connections', and `open` for the others. */
export interface SettingsSearch extends ConnectSearch {
  /** The account that signed in again (jess/api/oauth.py). */
  reconnected?: string;
  /** The service that just signed in, or was to when `sign_in` says why it didn't (jess/api/oauth.py). */
  server?: string;
  /** What I found of what you asked to connect. */
  found?: string;
  /** The new value of the secret open is asked for. */
  replace?: true;
  /** Whether to remove the account open is asked. */
  remove?: true;
  /** Whether what I see in the Drive of the account open is chosen. */
  drive?: true;
}

function settingsSearch(search: Record<string, unknown>): SettingsSearch {
  return {
    ...connectSearch(search),
    ...(typeof search.reconnected === "string" && { reconnected: search.reconnected }),
    ...(typeof search.server === "string" && { server: search.server }),
    ...(typeof search.found === "string" && { found: search.found }),
    ...(search.replace === true && { replace: true }),
    ...(search.remove === true && { remove: true }),
    ...(search.drive === true && { drive: true }),
  };
}

export const settingsPageRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/settings/$page",
  validateSearch: settingsSearch,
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
