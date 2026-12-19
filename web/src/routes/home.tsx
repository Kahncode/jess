import { useQuery } from "@tanstack/react-query";

import { describeReadiness, fetchReadiness } from "@/lib/readiness";

// How often the readiness is asked again while the screen is open
const READINESS_INTERVAL_MS = 15_000;

export function HomePage() {
  const { data } = useQuery({
    queryKey: ["ready"],
    queryFn: fetchReadiness,
    refetchInterval: READINESS_INTERVAL_MS,
  });
  const { status, words } = describeReadiness(data);
  return (
    <main className="grid min-h-dvh place-content-center justify-items-center gap-4 p-8">
      <span className="logo" role="img" aria-label="Jess" />
      <p className="wordmark">jess</p>
      <p className="readiness flex items-center gap-2 text-ink-muted" data-state={status}>
        <span
          aria-hidden="true"
          className={`size-2 rounded-full ${status === "ready" ? "bg-status-done" : status === "checking" ? "bg-status-idle" : "bg-status-failed"}`}
        />
        <span role="status">{words}</span>
      </p>
    </main>
  );
}
