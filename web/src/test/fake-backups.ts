// The backups as the API gives them: on this server alone, or in a bucket too.

import type { Schemas } from "@/api/client";

export function bucket(more: Partial<Schemas["BucketView"]> = {}): Schemas["BucketView"] {
  return {
    secret_id: "b",
    address: "storage.example.com",
    name: "jess-backups",
    copied_at: new Date().toISOString(),
    size_bytes: 1_200_000_000,
    copying: false,
    since: null,
    problem: null,
    problem_detail: null,
    ...more,
  };
}

export function backups(more: Partial<Schemas["BackupsView"]> = {}): Schemas["BackupsView"] {
  return {
    on_server_at: new Date().toISOString(),
    bucket: null,
    heartbeat: null,
    going_back: { earliest: null, last: null, undo: null },
    last_test: null,
    vault_answers: true,
    off_site_every_minutes: 60,
    ...more,
  };
}
