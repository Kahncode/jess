// The app's screens and settings pages: each adds itself here, in the same change that builds it. The router and the
// navigation read these lists, so an entry appears only once its screen exists (docs/guides/frontend-screens.md).

import { activityScreen } from "@/routes/activity/screen";
import { automationsScreen } from "@/routes/automations/screen";
import { brainScreen } from "@/routes/brain/screen";
import { chatsScreen } from "@/routes/chats/screen";
import { useInboxCount } from "@/routes/inbox/data";
import { inboxScreen } from "@/routes/inbox/screen";
import { projectsScreen } from "@/routes/projects/screen";
import { alonePage } from "@/routes/settings/alone-page";
import { backupsPage } from "@/routes/settings/backups-page";
import { connectionsPage } from "@/routes/settings/connections-page";
import { homeRoutePage } from "@/routes/settings/home-route-page";
import { howToWorkPage } from "@/routes/settings/how-to-work-page";
import { howYouWritePage } from "@/routes/settings/how-you-write-page";
import { notificationsPage } from "@/routes/settings/notifications-page";
import { devices, keys, spaces, you } from "@/routes/settings/pages";
import { scheduleRulesPage } from "@/routes/settings/schedule-rules-page";
import { skillsAndScriptsPage } from "@/routes/settings/skills-and-scripts-page";
import { themePage } from "@/routes/settings/theme-page";
import { toolsAndModelsPage } from "@/routes/settings/tools-and-models-page";
import { updatesPage } from "@/routes/settings/updates-page";
import { todayScreen } from "@/routes/today/screen";
import { weekScreen } from "@/routes/week/screen";
import { navigation } from "@/shell/navigation";
import type { Screen, SettingsPage } from "@/shell/registry";

// `satisfies`, not a type: the router keeps each route's own types
export const SCREENS = [
  todayScreen,
  inboxScreen,
  weekScreen,
  projectsScreen,
  chatsScreen,
  automationsScreen,
  brainScreen,
  activityScreen,
] as const satisfies readonly Screen[];

// In the order of the Settings list (setup-settings.js): You, How to work with me, How you write, Spaces,
// Schedule rules, What I can do alone, Connections, Notifications, Keys and formats, Theme, Tools and models,
// Skills and scripts, Devices, Updates, Backups. Browse from home is reached from Tools and models
export const SETTINGS_PAGES: readonly SettingsPage[] = [
  you,
  howToWorkPage,
  howYouWritePage,
  spaces,
  scheduleRulesPage,
  alonePage,
  connectionsPage,
  notificationsPage,
  keys,
  themePage,
  toolsAndModelsPage,
  homeRoutePage,
  skillsAndScriptsPage,
  devices,
  updatesPage,
  backupsPage,
];

export const NAVIGATION = navigation(SCREENS, SETTINGS_PAGES);

/** How many wait under each tab, by its address: the Inbox's cards. */
export function useTabCounts(): Readonly<Record<string, number>> {
  return { [inboxScreen.entry.to]: useInboxCount() };
}
