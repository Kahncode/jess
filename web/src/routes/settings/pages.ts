// The settings pages built so far, in the order of the Settings list (setup-settings.js), read by src/screens.ts.

import { DevicesPage } from "@/routes/settings/devices";
import { KeysPage } from "@/routes/settings/keys";
import { SpacesPage } from "@/routes/settings/spaces";
import { YouPage } from "@/routes/settings/you";
import type { SettingsPage } from "@/shell/registry";

export const you: SettingsPage = {
  id: "you",
  title: "You",
  about: "Your name, home and time zone",
  component: YouPage,
};

export const spaces: SettingsPage = {
  id: "spaces",
  title: "Spaces",
  about: "Work, personal, and your labels",
  component: SpacesPage,
};

export const keys: SettingsPage = {
  id: "keys",
  title: "Keys and formats",
  about: "Shortcuts, dates, times and amounts",
  component: KeysPage,
};

export const devices: SettingsPage = {
  id: "devices",
  title: "Devices",
  about: "Where you are signed in",
  component: DevicesPage,
};
