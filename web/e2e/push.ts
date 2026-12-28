// The fake push service (tests/fake_push_server.py), and the browser's own side of it, which a journey can't use: a
// real subscription would be with the browser's maker. The device it makes stands for this browser's subscription; what
// reaches it is then given to the app's service worker, as the browser does.

import type { APIRequestContext, Page } from "@playwright/test";

import { ADDRESS, PUSH } from "./stack";

interface Subscription {
  endpoint: string;
  p256dh: string;
  auth: string;
  key: string;
}
export interface Message {
  title: string;
  body: string;
  opens: string;
}

export class Push {
  private constructor(
    private readonly request: APIRequestContext,
    private readonly page: Page,
    private readonly device: string,
  ) {}

  /** This browser takes notifications once you allow them, from the fake push service. Before the page opens. */
  static async in(page: Page, key: string): Promise<Push> {
    const { request } = page;
    const made = await request.post(`${PUSH}/control/devices`, { data: { key } });
    const { id, subscription } = (await made.json()) as { id: string; subscription: Subscription };
    await page.context().grantPermissions(["notifications", "microphone"], { origin: ADDRESS });
    await page.addInitScript((given: Subscription) => {
      const bytes = (text: string) =>
        Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (c) =>
          c.charCodeAt(0),
        ).buffer;
      const subscribed = {
        endpoint: given.endpoint,
        options: { applicationServerKey: bytes(given.key) },
        getKey: (name: "p256dh" | "auth") => bytes(given[name]),
        unsubscribe: () => Promise.resolve(true),
      };
      const kept = () => localStorage.getItem("e2e-subscribed") !== null;
      PushManager.prototype.getSubscription = () =>
        Promise.resolve((kept() ? subscribed : null) as PushSubscription | null);
      PushManager.prototype.subscribe = () => {
        localStorage.setItem("e2e-subscribed", "yes");
        return Promise.resolve(subscribed as unknown as PushSubscription);
      };
    }, subscription);
    return new Push(request, page, id);
  }

  /** What reached the device, decrypted. */
  async messages(): Promise<Message[]> {
    return (await (
      await this.request.get(`${PUSH}/control/devices/${this.device}/messages`)
    ).json()) as Message[];
  }

  /** The browser gives the service worker what came, which shows it; then you press it. */
  async press(message: Message): Promise<void> {
    const worker = this.page.context().serviceWorkers()[0];
    if (!worker) throw new Error("The app has no service worker");
    await worker.evaluate(async (data) => {
      const scope = globalThis as unknown as {
        registration: ServiceWorkerRegistration;
        PushEvent: new (type: string, init: object) => Event;
        NotificationEvent: new (type: string, init: object) => Event;
      };
      dispatchEvent(new scope.PushEvent("push", { data }));
      let shown: Notification | undefined;
      while (!shown) {
        await new Promise((resolve) => setTimeout(resolve, 50));
        [shown] = await scope.registration.getNotifications();
      }
      dispatchEvent(
        new scope.NotificationEvent("notificationclick", { notification: shown, action: "" }),
      );
    }, JSON.stringify(message));
  }
}
