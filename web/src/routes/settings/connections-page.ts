// The Connections page's place in Settings: its address, and the secret open or to be replaced in it.

import { ConnectionsPage } from "@/routes/settings/connections";
import type { SettingsPage } from "@/shell/registry";

export const connectionsPage: SettingsPage = {
  id: "connections",
  title: "Connections",
  about: "Accounts, keys and logins",
  component: ConnectionsPage,
};
