// New after you finished (features §4b): once the app opens, it sends Jess this release's steps not done and features
// worth trying; Jess raises one Inbox card for each you never met, once. "Set it up" on one opens its step.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { write } from "@/lib/api";
import { newsOf, useFeatures, useSetupSteps, useStepsDone } from "@/routes/setup/data";
import { onboardingQuery } from "@/routes/setup/progress";

/** Send what is new once per opening of the app, when there is something: what can't go now goes next time. */
export function useSetupNews() {
  const steps = useSetupSteps();
  const done = useStepsDone(steps ?? []);
  const features = useFeatures();
  const { data: progress } = useQuery(onboardingQuery);
  const news = steps ? newsOf(steps, done, features, progress) : null;
  const sent = useRef(false);
  const key = news && JSON.stringify(news);
  useEffect(() => {
    if (sent.current || key === null) return;
    sent.current = true;
    const list: unknown = JSON.parse(key);
    if (Array.isArray(list) && list.length)
      void write("/api/onboarding/news", { news: list }).catch(() => null);
  }, [key]);
}
