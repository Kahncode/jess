// What the page can tell of the browser it runs in that its user agent doesn't say: the device's model, Brave, and
// whether it was opened as the installed app. All best effort: what a browser holds back is left out.

import type { Schemas } from "@/api/client";

/** What only some browsers have, so TypeScript's own `Navigator` leaves it out. */
interface BrowserHints {
  /** Chromium's. */
  userAgentData?: {
    brands?: { brand: string }[];
    getHighEntropyValues?: (hints: string[]) => Promise<{ model?: string }>;
  };
  /** Brave's. */
  brave?: unknown;
  /** Safari's on iPhone and iPad: opened from the Home Screen. */
  standalone?: boolean;
}

async function modelOf(hints: BrowserHints): Promise<string | null> {
  // An iPad's Safari says it is a Mac, and no Mac has a touch screen
  if (navigator.userAgent.includes("Macintosh") && navigator.maxTouchPoints > 1) return "iPad";
  try {
    const values = await hints.userAgentData?.getHighEntropyValues?.(["model"]);
    const model = values?.model?.trim() ?? "";
    return model === "" ? null : model;
  } catch {
    return null;
  }
}

function isInstalled(hints: BrowserHints): boolean {
  return (
    hints.standalone === true ||
    (typeof window.matchMedia === "function" &&
      window.matchMedia("(display-mode: standalone)").matches)
  );
}

export async function thisDevice(): Promise<Required<Schemas["DeviceReport"]>> {
  const hints = navigator as BrowserHints;
  return {
    model: await modelOf(hints),
    brave:
      Boolean(hints.brave) ||
      (hints.userAgentData?.brands ?? []).some(({ brand }) => brand === "Brave"),
    installed: isInstalled(hints),
  };
}
