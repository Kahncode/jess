// What the settings pages read and write: the user's settings, labels with their count, devices and passkeys.

import { queryOptions, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

export type Settings = Schemas["SettingsView"];
export type Space = Schemas["SpaceListed"];
export type Label = Schemas["LabelListed"];
export type Device = Schemas["DeviceView"];
export type Passkey = Schemas["PasskeyView"];

export const labelsQuery = liveQuery({
  queryKey: ["labels"],
  queryFn: async () => dataOf(await api.GET("/api/labels")),
  tables: ["labels", "item_labels"],
});

// Signing in and out writes no change set: refetched after each change made here
export const devicesQuery = queryOptions({
  queryKey: ["devices"],
  queryFn: async () => dataOf(await api.GET("/api/devices")),
});

export const passkeysQuery = queryOptions({
  queryKey: ["passkeys"],
  queryFn: async () => dataOf(await api.GET("/api/passkeys")),
});

/**
 * Change the settings given, the others staying: the line shows it with Undo, and every screen uses the new settings at
 * once, before the live stream says so.
 */
export function useChangeSettings() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useCallback(
    async (change: Partial<Schemas["ChangeSettings"]>) => {
      const written = await write((init) =>
        // Only what is given changes: the API's defaults never apply to the others
        api.PATCH("/api/settings", { body: change as Schemas["ChangeSettings"], ...init }),
      );
      queryClient.setQueryData(settingsQuery.queryKey, written.value);
      return written.value;
    },
    [write, queryClient],
  );
}

/** "23 tasks, 3 projects": what a space holds, or "Empty". */
export function holdsText(holds: Schemas["Holds"]): string {
  const counts: [number, string][] = [
    [holds.tasks, "task"],
    [holds.projects, "project"],
    [holds.goals, "goal"],
    [holds.objectives, "objective"],
    [holds.follow_ups, "follow-up"],
  ];
  const parts = counts
    .filter(([n]) => n > 0)
    .map(([n, word]) => `${String(n)} ${word}${n === 1 ? "" : "s"}`);
  return parts.length ? parts.join(", ") : "Empty";
}

export function isEmpty(holds: Schemas["Holds"]): boolean {
  return holds.tasks + holds.projects + holds.goals + holds.objectives + holds.follow_ups === 0;
}

/** A refusal's words: Jess's own for the codes it knows, else a plain one. */
export function refusalText(error: unknown, known: Readonly<Record<string, string>>): string {
  const code = (error as { code?: unknown } | null)?.code;
  const text = typeof code === "string" ? known[code] : undefined;
  return text ?? "That didn't work. Try again.";
}
