// The app reports its language and time zone to the server (tech §1.16, §3.10): when they differ from what it knows,
// at the start and each time the app comes back into view, as after a flight.

import { useEffect } from "react";

import { api, type Schemas } from "@/api/client";
import { withKey } from "@/lib/api";
import { deviceTimeZone } from "@/lib/format";

export function useDeviceReport(settings: Schemas["SettingsView"] | undefined) {
  useEffect(() => {
    if (!settings) return;
    const report = () => {
      const device = { locale: navigator.language, time_zone: deviceTimeZone() };
      if (device.locale === settings.locale && device.time_zone === settings.time_zone) return;
      // Refused or unreachable: told again next time
      void withKey((headers) => api.PUT("/api/settings/device", { body: device, headers })).catch(
        () => undefined,
      );
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") report();
    };
    report();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [settings]);
}
