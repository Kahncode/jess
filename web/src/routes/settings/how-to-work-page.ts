// How to work with me's place in Settings (src/screens.ts, SETTINGS_PAGES).

import { HowToWork } from "@/routes/settings/how-to-work";
import type { SettingsPage } from "@/shell/registry";

export const howToWorkPage: SettingsPage = {
  id: "how-to-work-with-me",
  title: "How to work with me",
  about: "What I should know, and my character",
  component: HowToWork,
};
