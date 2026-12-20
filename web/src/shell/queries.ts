// The queries the frame and every screen share: the user's settings and spaces, followed live.

import { api, dataOf } from "@/api/client";
import { liveQuery } from "@/shell/live";

export const settingsQuery = liveQuery({
  queryKey: ["settings"],
  queryFn: async () => dataOf(await api.GET("/api/settings")),
  tables: ["settings", "shortcuts"],
});

export const spacesQuery = liveQuery({
  queryKey: ["spaces"],
  queryFn: async () => dataOf(await api.GET("/api/spaces")),
  // What each holds changes with its items
  tables: ["spaces", "items"],
});

// The theme's files are on disk, not in a table: every Keep writes a change set, which another device sees
export const themeQuery = liveQuery({
  queryKey: ["theme"],
  queryFn: async () => dataOf(await api.GET("/api/theme")),
  tables: ["change_sets"],
});
