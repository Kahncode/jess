// Backups' place in Settings (src/screens.ts, SETTINGS_PAGES).

import { BackupsSettings } from "@/routes/settings/backups";
import type { SettingsPage } from "@/shell/registry";

export const backupsPage: SettingsPage = {
  id: "backups",
  title: "Backups",
  about: "Copies of everything, and going back",
  component: BackupsSettings,
};
