// The onboarding's progress, as Jess keeps it. Apart from data.ts, which reads the steps: a step may ask it whether it is
// done.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Progress = Schemas["OnboardingView"];

export const onboardingQuery = liveQuery({
  queryKey: ["onboarding"],
  queryFn: async () => dataOf(await api.GET("/api/onboarding")),
  tables: ["onboarding", "onboarding_marks"],
});
