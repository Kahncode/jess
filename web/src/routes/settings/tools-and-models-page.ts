// Tools and models' place in Settings (src/screens.ts, SETTINGS_PAGES).

import { ToolsAndModels } from "@/routes/settings/tools-and-models";
import type { SettingsPage } from "@/shell/registry";

export const toolsAndModelsPage: SettingsPage = {
  id: "tools-and-models",
  title: "Tools and models",
  about: "What I run on, and what it costs",
  component: ToolsAndModels,
};
