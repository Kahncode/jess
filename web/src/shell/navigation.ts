// The navigation, from the registry: the tabs, and Jess's menu, with Settings last once it has a page.

import { inOrder, type Screen, type ScreenEntry, type SettingsPage } from "@/shell/registry";

export const SETTINGS_ENTRY: ScreenEntry = {
  label: "Settings",
  to: "/settings",
  icon: "sliders",
  place: "menu",
  order: 100,
};

export interface Navigation {
  tabs: ScreenEntry[];
  /** The menu's groups, a line between them. */
  menu: ScreenEntry[][];
  /** Where the app opens: the first tab, else the first entry of the menu. */
  home: string;
}

export function navigation(screens: readonly Screen[], pages: readonly SettingsPage[]): Navigation {
  const entries = screens.map((screen) => screen.entry);
  const tabs = inOrder(entries.filter((entry) => entry.place === "tab"));
  const jess = inOrder(entries.filter((entry) => entry.place === "menu"));
  const menu = [jess, pages.length ? [SETTINGS_ENTRY] : []].filter((group) => group.length);
  const first = tabs[0] ?? jess[0] ?? (pages.length ? SETTINGS_ENTRY : undefined);
  return { tabs, menu, home: first?.to ?? "/" };
}

/** The entry the address is under, if any. */
export function currentEntry(nav: Navigation, pathname: string): ScreenEntry | undefined {
  return [...nav.tabs, ...nav.menu.flat()].find(
    (entry) => pathname === entry.to || pathname.startsWith(`${entry.to}/`),
  );
}
