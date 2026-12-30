// Browse from home's place in Settings (src/screens.ts, SETTINGS_PAGES): under Tools and models.

import { HomeRoutePage } from "@/routes/settings/home-route";
import type { SettingsPage } from "@/shell/registry";

export const homeRoutePage: SettingsPage = {
  id: "home-route",
  title: "Browse from home",
  about: "Through a computer of yours",
  component: HomeRoutePage,
  under: "tools-and-models",
};
