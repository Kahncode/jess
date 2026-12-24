// The routes of Settings: /settings, and /settings/<page id>. Not found while no page exists, so nothing links to them
// before (src/screens.ts, SETTINGS_PAGES).

import { createRoute, notFound } from "@tanstack/react-router";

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
export interface SettingsSearch {
  /** The account, or the secret, open. */
  open?: string;
  /** Its new value is asked for. */
  replace?: true;
  /** Whether to remove the account open is asked. */
  remove?: true;
  /** Back from a sign-in (jess/api/oauth.py): the account signed in to, the first time or again. */
  connected?: string;
  reconnected?: string;
  /** Why a sign-in failed, and of which account. */
  sign_in?: string;
  connection?: string;
}

const TEXTS = ["open", "connected", "reconnected", "sign_in", "connection"] as const;

function settingsSearch(search: Record<string, unknown>): SettingsSearch {
  const texts = TEXTS.filter((name) => typeof search[name] === "string");
  return {
    ...Object.fromEntries(texts.map((name) => [name, search[name]])),
    ...(search.replace === true && { replace: true }),
    ...(search.remove === true && { remove: true }),
  };
}

export const settingsPageRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/settings/$page",
  validateSearch: settingsSearch,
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
