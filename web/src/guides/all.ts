// Every setup guide of this release: guides.test.ts checks each.

import { BUCKET_GUIDES } from "@/guides/bucket";
import type { Guide } from "@/guides/guide";

export const GUIDES: readonly Guide[] = [...BUCKET_GUIDES];
