// The service worker (tech §1.16): the app opens with no network, what another app shares is queued, and what waits is
// sent once there is a network, the app closed too; notifications are shown, and open their card. Built by vite-plugin-pwa into /sw.js (vite.config.ts).

import { CacheableResponsePlugin } from "workbox-cacheable-response";
import { clientsClaim } from "workbox-core";
import type { WorkboxPlugin } from "workbox-core/types";
import { ExpirationPlugin } from "workbox-expiration";
import {
  cleanupOutdatedCaches,
  createHandlerBoundToURL,
  precacheAndRoute,
} from "workbox-precaching";
import { NavigationRoute, registerRoute } from "workbox-routing";
import { NetworkFirst } from "workbox-strategies";

import { askForSync, sendKept, SYNC_TAG } from "@/lib/captures-send";
import { pressed, type PushScope, showPushed } from "@/lib/pushed";
import { queueShare, SHARE_PATH, SHARED_ADDRESS } from "@/lib/shared-in";

interface Extendable extends Event {
  waitUntil: (work: Promise<unknown>) => void;
}
// The parts of a service worker's own scope used here: the app's types are a page's
declare const self: {
  __WB_MANIFEST: Parameters<typeof precacheAndRoute>[0];
  registration: ServiceWorkerRegistration;
  clients: PushScope["clients"];
  skipWaiting: () => Promise<void>;
  addEventListener: ((type: "fetch", listener: (event: Extendable & FetchParts) => void) => void) &
    ((type: "sync", listener: (event: Extendable & { tag: string }) => void) => void) &
    ((type: "push", listener: (event: Extendable & PushParts) => void) => void) &
    ((type: "notificationclick", listener: (event: Extendable & PressParts) => void) => void);
};
interface FetchParts {
  request: Request;
  respondWith: (answer: Promise<Response>) => void;
}
interface PushParts {
  data: { text: () => string } | null;
}
interface PressParts {
  notification: Notification;
  /** The button pressed; empty: the notification itself. */
  action: string;
}
/** The API's own addresses, from vite.config.ts. */
declare const __API_PATHS__: string[];

// A new version takes over at once, and the page reloads (src/main.tsx)
void self.skipWaiting();
clientsClaim();

// Before Workbox's own routes, which leave a POST alone
self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "POST" || new URL(request.url).pathname !== SHARE_PATH) return;
  event.respondWith(
    (async () => {
      await queueShare(await request.formData());
      // For when the app is closed before it sent them
      await askForSync(self.registration).catch(() => undefined);
      return Response.redirect(SHARED_ADDRESS, 303);
    })(),
  );
});

self.addEventListener("sync", (event) => {
  if (event.tag !== SYNC_TAG) return;
  event.waitUntil(
    sendKept().then((why) => {
      // The browser tries again later when this fails. Signed out: the app sends them once you signed in
      if (why && why !== "signed-out") throw new Error(`Captures wait: ${why}`);
    }),
  );
});

self.addEventListener("push", (event) => {
  event.waitUntil(showPushed(self, event.data?.text() ?? ""));
});

self.addEventListener("notificationclick", (event) => {
  event.waitUntil(pressed(self, event.notification, event.action));
});

// The app shell. No answer of the API is in it, and a navigation to an API address goes to the network
precacheAndRoute(self.__WB_MANIFEST);
cleanupOutdatedCaches();
registerRoute(
  new NavigationRoute(createHandlerBoundToURL("index.html"), {
    denylist: __API_PATHS__.map((path) => new RegExp(`^${path.replaceAll(".", "\\.")}(/|$)`)),
  }),
);
// The live theme, and the manifest that names its assistant (tech §1.19): the newest from Jess while it answers, else
// the one fetched last. The device remembers the version it loaded last (src/lib/theme.ts), so offline it asks for the
// very address it has
registerRoute(
  /\/api\/(theme\/live\/|manifest\.webmanifest$)/,
  new NetworkFirst({
    cacheName: "jess-theme",
    networkTimeoutSeconds: 3,
    plugins: [
      new CacheableResponsePlugin({ statuses: [200] }),
      new ExpirationPlugin({ maxEntries: 100 }),
      // Workbox's types aren't written for exactOptionalPropertyTypes
    ] as WorkboxPlugin[],
  }),
);
