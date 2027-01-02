// What the app reports of the device it runs on, at the start and each time it comes back into view: its language and
// time zone (tech §1.16, §3.10), as after a flight, and what names it in Settings, Devices (tech §1.9). Each is sent
// only when it differs from what the server knows. Its notifications are kept working then too.

import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, type Schemas } from "@/api/client";
import { withKey } from "@/lib/api";
import { deviceTimeZone } from "@/lib/format";
import { keepHere } from "@/lib/push-device";
import { thisDevice } from "@/shell/this-device";

/** Run `report` now, and each time the app comes back into view. */
function onEachOpening(report: () => void): () => void {
  const onVisible = () => {
    if (document.visibilityState === "visible") report();
  };
  report();
  document.addEventListener("visibilitychange", onVisible);
  return () => {
    document.removeEventListener("visibilitychange", onVisible);
  };
}

/** The device's time zone, read again each time the app comes back into view: after a flight, today is there. */
export function useDeviceZone(): string {
  const [zone, setZone] = useState(deviceTimeZone);
  useEffect(
    () =>
      onEachOpening(() => {
        setZone(deviceTimeZone());
      }),
    [],
  );
  return zone;
}

export function useDeviceReport(settings: Schemas["SettingsView"] | undefined) {
  useEffect(() => {
    if (!settings) return;
    return onEachOpening(() => {
      const device = { locale: navigator.language, time_zone: deviceTimeZone() };
      if (device.locale === settings.locale && device.time_zone === settings.time_zone) return;
      // Refused or unreachable: told again next time
      void withKey((headers) => api.PUT("/api/settings/device", { body: device, headers })).catch(
        () => undefined,
      );
    });
  }, [settings]);
}

async function reportName(queryClient: QueryClient) {
  const [device, { data: known }] = await Promise.all([thisDevice(), api.GET("/api/session")]);
  if (
    !known ||
    (known.model === device.model &&
      known.brave === device.brave &&
      known.installed === device.installed)
  )
    return;
  const { response } = await withKey((headers) =>
    api.PUT("/api/session", { body: device, headers }),
  );
  if (response.ok) await queryClient.invalidateQueries({ queryKey: ["devices"] });
}

/**
 * Asked of the server each time, not remembered: the installed app and the browser it came from share a session, so
 * the other one may have reported since.
 */
export function useDeviceNameReport() {
  const queryClient = useQueryClient();
  useEffect(
    () =>
      onEachOpening(() => {
        // Refused or unreachable: told again next time
        void reportName(queryClient).catch(() => undefined);
      }),
    [queryClient],
  );
}

/** Notifications this device takes keep coming to it, when what its browser gave Jess changed. */
export function useKeepHere() {
  useEffect(
    () =>
      onEachOpening(() => {
        // Out of reach: tried again next time
        void keepHere().catch(() => undefined);
      }),
    [],
  );
}
