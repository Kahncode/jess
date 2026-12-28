// A notification pressed while the app is open: the service worker names its page (src/lib/pushed.ts), which opens in
// this window. Signed out, signing in goes on to it. The notice shown in the app opens it the same way.

import type { QueryClient } from "@tanstack/react-query";
import type { AnyRouter } from "@tanstack/react-router";

import type { OpenTold } from "@/lib/pushed";
import { returnTo } from "@/lib/return-to";

declare module "@tanstack/react-router" {
  interface HistoryState {
    /** Each time a notification opens a page: also the page already open, whose card is then shown again. */
    asked?: string;
  }
}

type Router = Pick<AnyRouter, "navigate">;

export function openTold(router: Router, opens: string): void {
  void router.navigate({ href: returnTo(opens), state: { asked: crypto.randomUUID() } });
}

export function openWhatIsPressed(router: Router, queryClient: QueryClient): void {
  if (!("serviceWorker" in navigator)) return;
  navigator.serviceWorker.addEventListener("message", (event: MessageEvent<OpenTold | null>) => {
    if (event.data?.type !== "open-told") return;
    // A window long out of sight may not have its card yet
    void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    openTold(router, event.data.opens);
  });
}
