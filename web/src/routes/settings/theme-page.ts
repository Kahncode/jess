// Theme's place in Settings (src/screens.ts, SETTINGS_PAGES).

import { ThemeSettings } from "@/routes/settings/theme";
import type { SettingsPage } from "@/shell/registry";

export const themePage: SettingsPage = {
  id: "theme",
  title: "Theme",
  about: "Light, dark, or your own look",
  component: ThemeSettings,
};
