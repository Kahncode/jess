// The API's readiness (`GET /ready`, docs/guides/backend.md, Health), shown as words: a status is never a color alone.

export interface Readiness {
  database: "ok" | "unavailable";
  worker: "ok" | "stale" | "unknown";
}

export type Status = "checking" | "ready" | "not-ready";

// 200 and 503 both carry the body. Anything else, a network error included, means the API can't be reached: null.
export async function fetchReadiness(): Promise<Readiness | null> {
  try {
    const response = await fetch("/ready", { headers: { Accept: "application/json" } });
    const body = (await response.json()) as Partial<Readiness> | null;
    return typeof body?.database === "string" && typeof body.worker === "string"
      ? { database: body.database, worker: body.worker }
      : null;
  } catch {
    return null;
  }
}

// undefined while the first answer is awaited
export function describeReadiness(readiness: Readiness | null | undefined): {
  status: Status;
  words: string;
} {
  if (readiness === undefined) return { status: "checking", words: "Checking…" };
  if (readiness === null) return { status: "not-ready", words: "I can't reach the server." };
  if (readiness.database !== "ok") {
    return { status: "not-ready", words: "Not ready: my database doesn't answer." };
  }
  if (readiness.worker !== "ok") {
    return { status: "not-ready", words: "Not ready: my worker isn't running." };
  }
  return { status: "ready", words: "Ready." };
}
