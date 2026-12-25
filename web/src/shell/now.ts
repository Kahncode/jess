// The time, for what a screen draws by it: the line of now, what is next, and which day today is.

import { useEffect, useState } from "react";

const MINUTE = 60_000;

/** The time, as each minute begins, and at once when the app is looked at again: a device asleep runs no timer. */
export function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    let next: ReturnType<typeof setTimeout>;
    const tick = () => {
      clearTimeout(next);
      setNow(new Date());
      next = setTimeout(tick, MINUTE - (Date.now() % MINUTE));
    };
    const seen = () => {
      if (document.visibilityState === "visible") tick();
    };
    next = setTimeout(tick, MINUTE - (Date.now() % MINUTE));
    document.addEventListener("visibilitychange", seen);
    return () => {
      clearTimeout(next);
      document.removeEventListener("visibilitychange", seen);
    };
  }, []);
  return now;
}
