// The Skills and scripts page's place in Settings (src/screens.ts, SETTINGS_PAGES).

import { SkillsAndScripts } from "@/routes/settings/skills-and-scripts";
import type { SettingsPage } from "@/shell/registry";

export const skillsAndScriptsPage: SettingsPage = {
  id: "skills-and-scripts",
  title: "Skills and scripts",
  about: "What I learned to do, and what scripts may reach",
  component: SkillsAndScripts,
};
