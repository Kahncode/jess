// The bucket's setup: its address as a provider gives it, and its test, which saves the bucket once it passed.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type Schemas } from "@/api/client";
import type { BucketField } from "@/guides/bucket";
import { saveValue } from "@/lib/secure-field";
import { backupsQuery } from "@/routes/settings/backups-data";
import { useChangeSettings } from "@/routes/settings/data";
import { kitQuery } from "@/routes/settings/recovery-kit";
import { settingsQuery } from "@/shell/queries";

type BucketTest = Schemas["BucketTest"];

export interface BucketAddress {
  host: string;
  /** The bucket's name, when it follows the address. */
  name: string | null;
}

const ADDRESS = /^(?:https:\/\/)?([^\s/:?#@\\]+(?::\d+)?)(?:\/([a-z0-9][\w.-]*))?\/?$/i;

/** An address as a provider gives it, with https:// and the bucket's name or without. Null: anything else is in it. */
export function readAddress(typed: string): BucketAddress | null {
  const [, host, name] = ADDRESS.exec(typed.trim()) ?? [];
  return host === undefined ? null : { host, name: name ?? null };
}

const UNREADABLE =
  "I can't read that, so nothing was saved. The address is a name such as storage.example.com, with nothing after it but the bucket's name.";

// None of these saved anything, whenever they come
const REFUSED: Readonly<Record<string, string>> = {
  invalid_value: UNREADABLE,
  vault_cannot_open: "I can't open my vault, so nothing was saved.",
  updating: "I'm updating, back shortly. Nothing was saved.",
};

/** Why there is no result. `sent`: the bucket had reached Jess, so it may be saved though the answer was lost. */
function refusedText(error: unknown, sent: boolean): string {
  const code = error instanceof ApiError ? error.code : null;
  const known = code === null ? undefined : REFUSED[code];
  if (known) return known;
  if (sent)
    return "I lost the answer, so I can't tell whether the bucket was saved. Test it again.";
  return code === "secrets_unavailable"
    ? "My vault doesn't answer, so nothing was saved. Try again."
    : "That didn't work, so nothing was saved. Try again.";
}

function failedTest(error: unknown): BucketTest | null {
  if (!(error instanceof ApiError) || error.code !== "bucket_refused") return null;
  return (error.body as { test: BucketTest }).test;
}

interface Outcome {
  /** What the test found. Once it passed, the bucket is saved. */
  test: BucketTest | null;
  /** What didn't work besides, and whether anything was saved. */
  refused: string;
}

/** The four values of the bucket go through one secure field, as one value (shared/secrets_contract.py, Bucket). */
async function testAndSave(host: string, typed: Record<BucketField, string>): Promise<Outcome> {
  const value = { address: host, name: typed.name, key_id: typed.keyId, key: typed.key };
  const field = { opened: false };
  try {
    await saveValue(async (init) => {
      const answer = await api.POST("/api/backups/bucket/fields", init);
      field.opened = answer.response.ok;
      return answer;
    }, JSON.stringify(value));
    return { test: { write_read: null }, refused: "" };
  } catch (error) {
    const test = failedTest(error);
    return { test, refused: test ? "" : refusedText(error, field.opened) };
  }
}

/** Test what was typed, and save it once it passed. */
export function useBucketSetup() {
  const queryClient = useQueryClient();
  const change = useChangeSettings();
  const [{ test, refused }, setOutcome] = useState<Outcome>({ test: null, refused: "" });
  const [busy, setBusy] = useState(false);
  const saveLimit = async (gb: number): Promise<boolean> => {
    try {
      const held = await queryClient.query({ ...settingsQuery, staleTime: "static" });
      if (gb !== held.backup_limit_gb) await change({ backup_limit_gb: gb });
      return true;
    } catch {
      return false;
    }
  };
  const run = async (typed: Record<BucketField, string>, clear: () => void) => {
    const address = readAddress(typed.address);
    if (!address) {
      setOutcome({ test: null, refused: UNREADABLE });
      return;
    }
    setBusy(true);
    setOutcome({ test: null, refused: "" });
    const outcome = await testAndSave(address.host, typed);
    if (outcome.test?.write_read === null) {
      // The key stays typed until all is saved, to try again
      if (await saveLimit(parseInt(typed.limit, 10))) clear();
      else outcome.refused = "I couldn't save the size to warn you at. Test again to save it.";
    }
    // Saved or not: the vault may have it though its answer was lost. Before the outcome, which speaks of the new kit
    for (const { queryKey } of [backupsQuery, kitQuery])
      await queryClient.invalidateQueries({ queryKey });
    setOutcome(outcome);
    setBusy(false);
  };
  return { test, refused, busy, run };
}
