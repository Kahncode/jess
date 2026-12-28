// Whether the app is open and focused on this device: Jess then shows a notification here and pushes to no device (tech
// §3.12). Said every 30 seconds while it is, as Jess counts it for 75, and at once when it no longer is.

import { useEffect } from "react";

import { api } from "@/api/client";
import { CSRF_HEADER, IDEMPOTENCY_HEADER } from "@/lib/api";

const EVERY_MS = 30_000;

/** One try: said again later, one that comes late would be wrong by then. */
function tell(inFront: boolean) {
  const headers = { [CSRF_HEADER]: "1", [IDEMPOTENCY_HEADER]: crypto.randomUUID() };
  // Kept alive: the last one is said as the page goes
  void api
    .PUT("/api/push/in-front", { body: { in_front: inFront }, headers, keepalive: true })
    .catch(() => undefined);
}

export function useInFront() {
  useEffect(() => {
    let said = false;
    const say = (inFront: boolean) => {
      if (inFront || said) tell(inFront);
      said = inFront;
    };
    const look = () => {
      say(document.visibilityState === "visible" && document.hasFocus());
    };
    const changed = () => {
      if ((document.visibilityState === "visible" && document.hasFocus()) !== said) look();
    };
    const leave = () => {
      say(false);
    };
    look();
    const timer = setInterval(look, EVERY_MS);
    window.addEventListener("focus", changed);
    window.addEventListener("blur", changed);
    window.addEventListener("pagehide", leave);
    // Back from the browser's cache of pages
    window.addEventListener("pageshow", changed);
    document.addEventListener("visibilitychange", changed);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", changed);
      window.removeEventListener("blur", changed);
      window.removeEventListener("pagehide", leave);
      window.removeEventListener("pageshow", changed);
      document.removeEventListener("visibilitychange", changed);
      leave();
    };
  }, []);
}
