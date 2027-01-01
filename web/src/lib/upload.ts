// Uploading a file (features §5b), with how far it is. A page sends it with XMLHttpRequest, as fetch doesn't tell how much
// went; the service worker has only fetch, and nobody looking. One cut off fails, and is sent again whole by whoever
// asked: its id makes that safe (captures-send.ts).

import { useSyncExternalStore } from "react";

// Nothing went for that long: the connection is gone, whatever the browser believes
const STALLED_MS = 60_000;
// All of it went: Jess writes it down
const ANSWER_MS = 600_000;

const shares = new Map<string, number>();
const listeners = new Set<() => void>();

function note(id: string, share: number | null) {
  if (share === null) shares.delete(id);
  else shares.set(id, share);
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** How much of it went, 0 to 1; null while this page isn't sending it. */
export function useUploaded(id: string): number | null {
  return useSyncExternalStore(subscribe, () => shares.get(id) ?? null);
}

type Said = Record<string, string>;
type Content = ArrayBuffer | Uint8Array<ArrayBuffer>;

/** Send bytes, and say how much of them went as they go, 0 to 1. Rejects as fetch does when no answer came. */
export function sendBytes(
  method: "POST" | "PUT",
  address: string,
  headers: Said,
  content: Content,
  onShare: (share: number) => void,
): Promise<Response> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const within = (ms: number) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        request.abort();
      }, ms);
    };
    request.open(method, address);
    for (const [name, value] of Object.entries(headers)) request.setRequestHeader(name, value);
    request.upload.addEventListener("progress", ({ loaded, total }) => {
      within(STALLED_MS);
      if (total) onShare(loaded / total);
    });
    request.upload.addEventListener("load", () => {
      within(ANSWER_MS);
    });
    request.addEventListener("load", () => {
      const headers = new Headers();
      for (const name of ["Content-Type", "Retry-After"]) {
        const value = request.getResponseHeader(name);
        if (value !== null) headers.set(name, value);
      }
      resolve(new Response(request.responseText, { status: request.status, headers }));
    });
    for (const failure of ["error", "abort"] as const)
      request.addEventListener(failure, () => {
        // As fetch does when there was no answer
        reject(new TypeError("The upload was cut off"));
      });
    request.addEventListener("loadend", () => {
      clearTimeout(timer);
    });
    within(STALLED_MS);
    request.send(content);
  });
}

/** Send a file. Rejects when no answer came. */
export function upload(
  address: string,
  headers: Said,
  content: Content,
  id: string,
): Promise<Response> {
  if (typeof XMLHttpRequest !== "undefined") {
    note(id, 0);
    return sendBytes("POST", address, headers, content, (share) => {
      note(id, share);
    }).finally(() => {
      note(id, null);
    });
  }
  return fetch(address, {
    method: "POST",
    credentials: "same-origin",
    headers,
    body: content,
    signal: AbortSignal.timeout(ANSWER_MS),
  });
}
