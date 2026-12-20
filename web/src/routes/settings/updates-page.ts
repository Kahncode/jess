// Updates' place in Settings (src/screens.ts, SETTINGS_PAGES).

import { UpdatesSettings } from "@/routes/settings/updates";
import type { SettingsPage } from "@/shell/registry";

export const updatesPage: SettingsPage = {
  id: "updates",
  title: "Updates",
  about: "New versions, and when they come",
  component: UpdatesSettings,
};
