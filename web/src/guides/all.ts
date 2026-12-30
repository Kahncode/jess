// Every setup guide of this release: guides.test.ts checks each.

import { BUCKET_GUIDES } from "@/guides/bucket";
import type { Guide } from "@/guides/guide";
import { googleGuide } from "@/guides/google";
import { heartbeatGuide } from "@/guides/heartbeat";
import { homeRouteGuide } from "@/guides/home-route";
import { mapsGuide } from "@/guides/maps";
import { OPENROUTER_GUIDE } from "@/guides/openrouter";

const GOOGLE = {
  address: "https://jess.example.ts.net/oauth/google/callback",
  project: null,
  mail: true,
};

export const GUIDES: readonly Guide[] = [
  ...BUCKET_GUIDES,
  heartbeatGuide(60),
  googleGuide("personal", GOOGLE),
  googleGuide("work", { ...GOOGLE, project: "123456789012", mail: false }),
  mapsGuide(null),
  homeRouteGuide(),
  OPENROUTER_GUIDE,
];
