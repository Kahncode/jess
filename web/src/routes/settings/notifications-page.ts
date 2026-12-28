// Notifications' place in Settings (src/screens.ts, SETTINGS_PAGES).

import { NotificationsPage } from "@/routes/settings/notifications";
import type { SettingsPage } from "@/shell/registry";

export const notificationsPage: SettingsPage = {
  id: "notifications",
  title: "Notifications",
  about: "What may interrupt you, and where",
  component: NotificationsPage,
};
