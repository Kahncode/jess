// Whether the window is a phone's, for a screen that draws something else there, such as one day in place of the week.

import { useSyncExternalStore } from "react";

// As the styles have it (plan.css, screens.css)
const PHONE = "(max-width: 760px)";

const media = () =>
  typeof window.matchMedia === "function" ? window.matchMedia(PHONE) : undefined;

export function usePhone(): boolean {
  return useSyncExternalStore(
    (changed) => {
      const query = media();
      query?.addEventListener("change", changed);
      return () => {
        query?.removeEventListener("change", changed);
      };
    },
    () => media()?.matches ?? false,
  );
}
