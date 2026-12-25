// Settings, Schedule rules, as a page of Settings.

import { ScheduleRulesPage } from "@/routes/settings/schedule-rules";
import type { SettingsPage } from "@/shell/registry";

export const scheduleRulesPage: SettingsPage = {
  id: "schedule-rules",
  title: "Schedule rules",
  about: "When I plan what",
  component: ScheduleRulesPage,
};
