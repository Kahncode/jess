// What a screen and a settings page give to be listed: the navigation is built from src/screens.ts, so nothing is
// listed before its screen exists (docs/guides/frontend-screens.md, Adding a screen).

import type { AnyRoute } from "@tanstack/react-router";
import type { ComponentType } from "react";

import type { IconName } from "@/components/actions";

export interface ScreenEntry {
  label: string;
  /** Its address, which the router answers. */
  to: string;
  icon: IconName;
  /** A tab (Today, Inbox, Week, Projects), or an entry of Jess's menu under the logo. */
  place: "tab" | "menu";
  /**
   * Its rank among the others of its place, as DESIGN.md orders them. Tabs: Today 10, Inbox 20, Week 30, Projects 40.
   * The menu: Chats 10, Automations 20, Brain 30, Activity 40; Settings comes last, after a line.
   */
  order: number;
}

export interface Screen {
  entry: ScreenEntry;
  /** Its route, a child of `frameRoute` (src/shell/frame-route.ts). */
  route: AnyRoute;
  /** Its other addresses, such as the whole page of one of its items: children of `frameRoute` too. */
  more?: readonly AnyRoute[];
}

export interface SettingsPage {
  /** Its address: /settings/<id>. */
  id: string;
  title: string;
  /** One line under its title in the phone's list. */
  about: string;
  component: ComponentType;
  /** The page it is reached from, by its id: it is then not in the list, where that page stays marked. */
  under?: string;
}

export function inOrder<T extends { order: number }>(entries: readonly T[]): T[] {
  return [...entries].sort((a, b) => a.order - b.order);
}
