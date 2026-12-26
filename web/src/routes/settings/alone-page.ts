// Settings, What I can do alone, as a page of Settings.

import { AlonePage } from "@/routes/settings/alone";
import { ALONE } from "@/routes/settings/alone-data";
import type { SettingsPage } from "@/shell/registry";

export const alonePage: SettingsPage = {
  id: ALONE,
  title: "What I can do alone",
  about: "What I do without asking",
  component: AlonePage,
};
