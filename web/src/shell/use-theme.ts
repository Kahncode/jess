// The user's theme in the frame (tech §1.19): loaded while the frame is shown, and following what Jess says of it. The
// theme itself is src/lib/theme.ts.

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import type { Schemas } from "@/api/client";
import { setLiveTheme, startTheme } from "@/lib/theme";
import { themeQuery } from "@/shell/queries";

/** Loads the theme while the frame is shown, and follows what Jess says of it. Offline, the device's last word holds. */
export function useTheme(settings: Schemas["SettingsView"] | undefined) {
  useEffect(() => startTheme(), []);
  const { data: theme } = useQuery(themeQuery);
  const enabled = settings?.theme_enabled;
  const version = theme === undefined ? undefined : (theme.live?.kept_at ?? null);
  const json = theme?.live?.theme_json;
  useEffect(() => {
    if (enabled === undefined || version === undefined) return;
    setLiveTheme(enabled ? version : null, json);
  }, [enabled, version, json]);
}
