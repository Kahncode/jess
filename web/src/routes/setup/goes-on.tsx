// Over a chat opened from the onboarding: the way back to it, until it is finished.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { onboardingQuery } from "@/routes/setup/progress";

export function SetupGoesOn() {
  const { data: progress } = useQuery(onboardingQuery);
  if (!progress || progress.finished_at) return null;
  return (
    <p className="small muted">
      I work on this while you go on.{" "}
      <Link className="link" to="/setup">
        Go on with the setup
      </Link>
    </p>
  );
}
