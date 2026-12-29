// What this device's browser allows of notifications (features §22), for Settings and the onboarding.

import { useEffect, useRef, useState } from "react";

import { allowHere, pushHere } from "@/lib/push-device";

export const NOT_TURNED_ON = "I couldn't turn them on here. Try again.";

/** What the browser allows here, looked at again when you come back from changing it, and `ask`, for a tap alone. */
export function useHere() {
  const [here, setHere] = useState(pushHere);
  const asking = useRef<Promise<void> | null>(null);
  useEffect(() => {
    const look = () => {
      setHere(pushHere());
    };
    window.addEventListener("focus", look);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.removeEventListener("focus", look);
      document.removeEventListener("visibilitychange", look);
    };
  }, []);
  // A second tap waits for the first
  const ask = () =>
    (asking.current ??= allowHere()
      .then(setHere)
      .finally(() => {
        asking.current = null;
      }));
  return { here, ask };
}
