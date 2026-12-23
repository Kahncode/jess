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

export const settingsPageRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/settings/$page",
  // Connections: the secret open, and whether its new value is asked for
  validateSearch: (search: Record<string, unknown>): { open?: string; replace?: boolean } => ({
    ...(typeof search.open === "string" && { open: search.open }),
    ...(search.replace === true && { replace: true }),
  }),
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
