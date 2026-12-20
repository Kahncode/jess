// Jess is updating (tech §1.10): the API refuses writes with 503 `updating` while the updater holds it read-only. The
// app then says so and keeps showing what it has. The state ends with the next write that goes through, when the live
// stream opens again (the API restarted), or after the answer's Retry-After, when a new write finds out again.

import { useSyncExternalStore } from "react";

const DEFAULT_RETRY_AFTER_S = 60;

let updating = false;
// In how many seconds Jess expected to be back, when it last said
let backInS: number | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();

function set(value: boolean) {
  clearTimeout(timer);
  if (!value) backInS = null;
  if (updating === value) return;
  updating = value;
  for (const listener of listeners) listener();
}

/** Ends the read-only state: Jess answers again. */
export function updatingEnded() {
  set(false);
}

function started(retryAfter: string | null) {
  const seconds = Number(retryAfter) || DEFAULT_RETRY_AFTER_S;
  backInS = seconds;
  set(true);
  for (const listener of listeners) listener();
  timer = setTimeout(updatingEnded, seconds * 1000);
}

/** Every write's answer passes here, with its body when it was already read. */
export function noteAnswer(response: Response, body?: unknown) {
  if (response.ok) {
    updatingEnded();
    return;
  }
  if (response.status !== 503) return;
  const refused = body === undefined ? response.clone().json() : Promise.resolve(body);
  void refused
    .then((answer: unknown) => {
      if ((answer as { error?: unknown } | null)?.error === "updating")
        started(response.headers.get("Retry-After"));
    })
    .catch(() => undefined);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Whether Jess is updating, so nothing can change. */
export function useUpdating(): boolean {
  return useSyncExternalStore(subscribe, () => updating);
}

/** In how many seconds Jess expected to be back from an update, when it last said; null when it isn't updating. */
export function useUpdatingBackInS(): number | null {
  return useSyncExternalStore(subscribe, () => backInS);
}
