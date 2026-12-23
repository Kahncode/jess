// What Settings, Backups reads, its words, and setting up the bucket: its test, which saves it once it passed.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import type { BucketField } from "@/guides/bucket";
import type { Formatter } from "@/lib/format";
import { saveValue } from "@/lib/secure-field";
import { refusalText, useChangeSettings } from "@/routes/settings/data";
import { kitQuery } from "@/routes/settings/recovery-kit";
import { liveQuery } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";

export type Backups = Schemas["BackupsView"];
export type Bucket = Schemas["BucketView"];
export type BucketTest = Schemas["BucketTest"];

/** The address of the bucket's setup, in the Backups page. */
export const BUCKET_SETUP = "/settings/backups?open=bucket";
const REFRESH_MS = 60_000;

export const backupsQuery = {
  ...liveQuery({
    queryKey: ["backups"],
    queryFn: async () => dataOf(await api.GET("/api/backups")),
    // Each use of the bucket's key has its entry in Activity
    tables: ["change_sets", "runs"],
  }),
  // Backups on the server change with nothing in the live stream
  refetchInterval: REFRESH_MS,
};

/** "Every hour", "Every 15 min", "Every day". */
export function everyText(minutes: number): string {
  if (minutes === 60) return "Every hour";
  if (minutes === 24 * 60) return "Every day";
  return minutes % 60 === 0 ? `Every ${String(minutes / 60)} h` : `Every ${String(minutes)} min`;
}

export function onServerText(format: Formatter, backups: Backups): string {
  return backups.on_server_at
    ? `${format.ago(backups.on_server_at)}. Every change, kept 7 days`
    : "Not yet. The first one is made tonight";
}

export function inBucketText(format: Formatter, backups: Backups, bucket: Bucket): string {
  const last = bucket.copied_at
    ? format.when(bucket.copied_at)
    : bucket.copying
      ? "The first copy is on its way"
      : "Not yet";
  return `${last}. ${everyText(backups.off_site_every_minutes)}, kept for good`;
}

const REFUSED = {
  invalid_value:
    "I can't read that. The address is a name such as storage.example.com, with no path.",
  secrets_unavailable: "My vault doesn't answer, so nothing was saved. Try again.",
  vault_cannot_open: "I can't open my vault, so nothing was saved.",
  updating: "I'm updating, back shortly. Nothing was saved.",
};

function failedTest(error: unknown): BucketTest | null {
  if (!(error instanceof ApiError) || error.code !== "bucket_refused") return null;
  return (error.body as { test: BucketTest }).test;
}

/** The address as it is pasted, down to its host. */
const hostOf = (address: string) => address.replace(/^https:\/\//i, "").replace(/\/+$/, "");

/**
 * Test what was typed, and save it once it passed. The four values of the bucket go through one secure field, as one
 * value (shared/secrets_contract.py, Bucket).
 */
export function useBucketSetup() {
  const queryClient = useQueryClient();
  const change = useChangeSettings();
  const [test, setTest] = useState<BucketTest | null>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const setLimit = async (gb: number) => {
    const held = await queryClient.query({ ...settingsQuery, staleTime: "static" });
    if (gb !== held.backup_limit_gb) await change({ backup_limit_gb: gb });
  };
  const run = async (typed: Record<BucketField, string>, clear: () => void) => {
    setBusy(true);
    setRefused("");
    setTest(null);
    try {
      await saveValue(
        (init) => api.POST("/api/backups/bucket/fields", init),
        JSON.stringify({
          address: hostOf(typed.address),
          name: typed.name,
          key_id: typed.keyId,
          key: typed.key,
        }),
      );
      clear();
      setTest({ write_read: null, lock: null, expiry: null });
      await setLimit(parseInt(typed.limit, 10));
    } catch (error) {
      const failed = failedTest(error);
      if (failed) setTest(failed);
      else setRefused(refusalText(error, REFUSED));
    } finally {
      // Saved or not: the vault may have it though its answer was lost
      for (const { queryKey } of [backupsQuery, kitQuery])
        await queryClient.invalidateQueries({ queryKey });
      setBusy(false);
    }
  };
  return { test, refused, busy, run };
}
