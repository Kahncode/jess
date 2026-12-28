// How you write's place in Settings (src/screens.ts, SETTINGS_PAGES).

import { HowYouWrite } from "@/routes/settings/how-you-write";
import { HOW_YOU_WRITE } from "@/routes/writing/data";
import type { SettingsPage } from "@/shell/registry";

export const howYouWritePage: SettingsPage = {
  id: HOW_YOU_WRITE,
  title: "How you write",
  about: "What I write in your name sounds like you",
  component: HowYouWrite,
};
