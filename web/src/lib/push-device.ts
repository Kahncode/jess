// Notifications on this device (tech §3.12): what its browser allows, and its subscription, which Jess sends them to.
// The permission is asked for by `allowHere` alone, which only a tap may call.

import { api, dataOf, send } from "@/api/client";

/**
 * What can be done here: `on-home-screen`, an iPhone or iPad shows them only once the app is there; `none`, this browser
 * has none; else what you answered it: `ask` not yet, `allowed` or `blocked`.
 */
export type Here = "on-home-screen" | "none" | "ask" | "allowed" | "blocked";

const isApple = () =>
  /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  // An iPad's Safari says it is a Mac, and no Mac has a touch screen
  (navigator.userAgent.includes("Macintosh") && navigator.maxTouchPoints > 1);

const isInstalled = () => (navigator as { standalone?: boolean }).standalone === true;

export function pushHere(): Here {
  const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (!able) return isApple() && !isInstalled() ? "on-home-screen" : "none";
  const answered = { default: "ask", granted: "allowed", denied: "blocked" } as const;
  return answered[Notification.permission];
}

const base64url = (bytes: ArrayBuffer | null) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes ?? new ArrayBuffer())))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");

const keyOf = (subscription: PushSubscription) =>
  base64url(subscription.options.applicationServerKey);

/** Subscribe with Jess's key, in the place of a subscription made with another, and tell Jess. */
async function subscribe(registration: ServiceWorkerRegistration, key: string): Promise<void> {
  const { pushManager } = registration;
  let subscription = await pushManager.getSubscription();
  if (subscription && keyOf(subscription) !== key) {
    await subscription.unsubscribe();
    subscription = null;
  }
  subscription ??= await pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: key,
  });
  const body = {
    endpoint: subscription.endpoint,
    p256dh: base64url(subscription.getKey("p256dh")),
    auth: base64url(subscription.getKey("auth")),
    key,
  };
  await send((init) => api.PUT("/api/push/device", { body, ...init }));
}

const pushKey = async () => dataOf(await api.GET("/api/push"));

/** Ask the browser, from a tap, then have them sent here. What you answered it; throws when it couldn't be set up. */
export async function allowHere(): Promise<Here> {
  // First, before anything is waited for: Safari asks only right after the tap
  await Notification.requestPermission();
  const here = pushHere();
  if (here !== "allowed") return here;
  const [registration, { key }] = await Promise.all([navigator.serviceWorker.ready, pushKey()]);
  await subscribe(registration, key);
  return here;
}

/** This browser no longer takes them, once Jess no longer sends them here. */
export async function forgetHere(): Promise<void> {
  if (pushHere() !== "allowed") return;
  const registration = await navigator.serviceWorker.ready;
  await (await registration.pushManager.getSubscription())?.unsubscribe();
}

/** Whether Jess has a subscription of this device, one made with a key it no longer has included. */
async function isKept(): Promise<boolean> {
  const [{ id }, devices] = await Promise.all([
    api.GET("/api/session").then(dataOf),
    api.GET("/api/push/devices").then(dataOf),
  ]);
  return devices.some((device) => device.id === id && device.on);
}

/**
 * As the app opens: subscribe again when what this device had no longer works, as Jess's key changed or its browser
 * dropped it. Never asks, and never turns on what was turned off, here or from another device: its browser then forgets
 * it too.
 */
export async function keepHere(): Promise<void> {
  if (pushHere() !== "allowed") return;
  const [registration, { key, on }] = await Promise.all([navigator.serviceWorker.ready, pushKey()]);
  const subscription = await registration.pushManager.getSubscription();
  if (on && subscription && keyOf(subscription) === key) return;
  if (on || (await isKept())) await subscribe(registration, key);
  else await subscription?.unsubscribe();
}
