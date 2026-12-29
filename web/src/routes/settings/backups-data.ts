// What Settings, Backups reads, its words, and the heartbeat's setup: a test, which saves what was typed once it passed.
// The bucket's is in bucket-setup-data.ts.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, dataOf, send, type Schemas } from "@/api/client";
import type { Results } from "@/guides/guide";
import { type HeartbeatField, type HeartbeatProblem, signTimes } from "@/guides/heartbeat";
import type { Formatter } from "@/lib/format";
import { refusalText } from "@/routes/settings/data";
import { inSentence } from "@/routes/settings/device-names";
import { liveQuery } from "@/shell/live";

export type Backups = Schemas["BackupsView"];
export type Bucket = Schemas["BucketView"];
export type Heartbeat = Schemas["HeartbeatView"];
export type HeartbeatResults = Results<HeartbeatField, HeartbeatProblem>;

/** The address of the Backups page. */
export const BACKUPS = "/settings/backups";
/** The address of the bucket's setup, in the Backups page. */
export const BUCKET_SETUP = "/settings/backups?open=bucket";
/** The address of the heartbeat's setup, in the Backups page. */
export const HEARTBEAT_SETUP = "/settings/backups?open=heartbeat";
const REFRESH_MS = 60_000;

export const backupsQuery = {
  ...liveQuery({
    queryKey: ["backups"],
    queryFn: async () => dataOf(await api.GET("/api/backups")),
    // A copy to the bucket is a run
    tables: ["change_sets", "runs"],
  }),
  // Backups on the server, and the heartbeat's signs, change with nothing in the live stream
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

/** "Tue 01/12: restored and checked": the monthly restore test, which the server runs on the 1st. */
export function lastTestText(format: Formatter, test: Backups["last_test"]): string {
  if (!test) return "Not yet. I restore the last one on the 1st of each month";
  return `${format.day(test.at)}: ${test.outcome === "passed" ? "restored and checked" : "it failed. Your Inbox says why"}`;
}

export interface SignSeen {
  text: string;
  /** Nothing arrived for longer than the service waits before it alerts you. */
  late: boolean;
}

/** "Last sign 3 min ago", "Last sign today 14:00": the hourly one by its time. */
export function signSeen(
  format: Formatter,
  sign: HeartbeatField,
  at: string | null,
  offSiteMinutes: number,
  now: Date = new Date(),
): SignSeen {
  if (at === null) return { text: "No sign yet", late: true };
  const { period, grace } = signTimes(offSiteMinutes)[sign];
  const late = now.getTime() - new Date(at).getTime() > (period + grace) * 60_000;
  const when = sign === "alive" && !late ? format.ago(at, now) : format.when(at, now);
  return { text: `${late ? "No sign since" : "Last sign"} ${inSentence(when)}`, late };
}

const HEARTBEAT_REFUSED = {
  invalid_value: "I can't read that. Each address starts with https://, copied whole.",
  secrets_unavailable: "My vault doesn't answer, so nothing was saved. Try again.",
  vault_cannot_open: "I can't open my vault, so nothing was saved.",
  updating: "I'm updating, back shortly. Nothing was saved.",
};

function heartbeatResults(error: unknown): HeartbeatResults | null {
  if (!(error instanceof ApiError) || error.code !== "heartbeat_refused") return null;
  const { test } = error.body as { test: Schemas["HeartbeatTest"] };
  const named = (sign: HeartbeatField) => {
    const problem = test[sign];
    return problem === null || problem === "same" ? problem : (`${sign}_${problem}` as const);
  };
  return { alive: named("alive"), backups: named("backups") };
}

/** Send a test sign to each address typed, and save them once both arrived. */
export function useHeartbeatSetup() {
  const queryClient = useQueryClient();
  const [test, setTest] = useState<HeartbeatResults | null>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (typed: Record<HeartbeatField, string>) => {
    setBusy(true);
    setRefused("");
    setTest(null);
    try {
      const body = { alive: typed.alive, backups: typed.backups };
      await send((init) => api.PUT("/api/backups/heartbeat", { body, ...init }));
      setTest({ alive: null, backups: null });
    } catch (error) {
      const failed = heartbeatResults(error);
      if (failed) setTest(failed);
      else setRefused(refusalText(error, HEARTBEAT_REFUSED));
    } finally {
      // Saved or not: they may be kept though its answer was lost
      await queryClient.invalidateQueries({ queryKey: backupsQuery.queryKey });
      setBusy(false);
    }
  };
  return { test, refused, busy, run };
}
