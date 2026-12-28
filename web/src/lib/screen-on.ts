// The screen kept on while you record, or while Jess reads aloud: a phone that locks stops both.

/** The screen stays on until this is called; it goes off by itself when the app is hidden, and is asked again after. */
export function keepScreenOn(): () => void {
  let held: WakeLockSentinel | undefined;
  let over = false;
  const ask = () => {
    if (document.visibilityState !== "visible") return;
    const wakeLock = (navigator as { wakeLock?: WakeLock }).wakeLock;
    void wakeLock
      ?.request("screen")
      .then((sentinel) => {
        if (over) void sentinel.release();
        else held = sentinel;
      })
      .catch(() => undefined);
  };
  ask();
  document.addEventListener("visibilitychange", ask);
  return () => {
    over = true;
    document.removeEventListener("visibilitychange", ask);
    void held?.release();
  };
}
