// Every setup guide of this release: guides.test.ts checks each.

import { BUCKET_GUIDES } from "@/guides/bucket";
import { googleGuide } from "@/guides/google";
import type { Guide } from "@/guides/guide";
import { heartbeatGuide } from "@/guides/heartbeat";

export const GUIDES: readonly Guide[] = [
  ...BUCKET_GUIDES,
  heartbeatGuide(60),
  googleGuide("personal", "https://jess.example.ts.net"),
  googleGuide("work", "https://jess.example.ts.net"),
];
