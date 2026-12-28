// What the service worker does with a notification (tech §3.12): shows it, under the assistant's icon, and on a press
// opens its card, in the window already open if there is one, or says "Less of this". Nothing here touches the page.

import { write } from "@/lib/api";
import { LESS_PATH, type Told, toldOf } from "@/lib/told";

/** The parts of the service worker's scope used here. */
export interface PushScope {
  registration: Pick<ServiceWorkerRegistration, "showNotification">;
  clients: {
    matchAll: (options: { type: "window"; includeUncontrolled: boolean }) => Promise<Window[]>;
    openWindow: (address: string) => Promise<unknown>;
  };
}
interface Window {
  focus: () => Promise<unknown>;
  postMessage: (message: OpenTold) => void;
}

/** Said to the app's window: open this page. */
export interface OpenTold {
  type: "open-told";
  opens: string;
}

/** What a shown notification remembers. */
interface Kept {
  told: Told;
  /** The change "Less of this" on it made, to undo. */
  undo?: string | undefined;
}

type Pressable = Pick<Notification, "data" | "close">;

const MANIFEST = "/api/manifest.webmanifest";
const OWN_ICON = "/icons/icon-192.png";
const UNREAD: Told = {
  id: "unread",
  title: "Something needs you",
  body: "",
  opens: "/inbox",
  less: [],
};
// The notification waits for its icon no longer than this
const ICON_MS = 3000;

/** The assistant's icon: its theme's, or Jess's own. */
async function icon(): Promise<string> {
  // Out of reach: the manifest kept with the theme
  const answer =
    (await fetch(MANIFEST, { signal: AbortSignal.timeout(ICON_MS) }).catch(() => undefined)) ??
    (await caches.match(MANIFEST).catch(() => undefined));
  if (!answer?.ok) return OWN_ICON;
  const { icons } = (await answer.json()) as { icons?: { src?: string }[] };
  return icons?.[0]?.src ?? OWN_ICON;
}

async function show({ registration }: PushScope, kept: Kept) {
  const { told, undo } = kept;
  const actions = [{ action: "open", title: "Open" }];
  if (undo) actions.push({ action: "undo", title: "Undo" });
  else if (told.less.length) actions.push({ action: "less", title: "Less of this" });
  await registration.showNotification(told.title, {
    body: told.body,
    icon: await icon(),
    // Sent twice, it is shown once
    tag: told.id,
    data: kept,
    actions,
  } as NotificationOptions);
}

/** Show what the push service brought. The browser wants one shown for each, even one that can't be read. */
export async function showPushed(scope: PushScope, json: string): Promise<void> {
  await show(scope, { told: toldOf(json) ?? UNREAD });
}

async function open({ clients }: PushScope, opens: string) {
  // The one looked at last comes first
  const [window] = await clients.matchAll({ type: "window", includeUncontrolled: true });
  if (!window) {
    await clients.openWindow(opens);
    return;
  }
  window.postMessage({ type: "open-told", opens });
  // Some browsers refuse: the page is open all the same
  await window.focus().catch(() => undefined);
}

const FAILED = "I couldn't do that. Open it and try again there.";

/** "Less of this", without opening the app: what it then waits for takes its place, with Undo. */
async function less(scope: PushScope, told: Told) {
  let said: Kept = { told: { ...told, body: FAILED } };
  try {
    const answer = await write(LESS_PATH, { notifications: told.less });
    if (answer.ok) {
      const { change_set_id, value } = (await answer.json()) as {
        change_set_id: string | null;
        value: string;
      };
      said = { told: { ...told, body: value }, undo: change_set_id ?? undefined };
    }
  } catch {
    // Out of reach
  }
  await show(scope, said);
}

async function undo(scope: PushScope, told: Told, change: string) {
  const answer = await write(`/api/activity/${encodeURIComponent(change)}/undo`).catch(() => null);
  const body = answer?.ok ? "Undone. I tell you of this again." : FAILED;
  await show(scope, { told: { ...told, body } });
}

/** A press on one shown: on it, or on one of its buttons. */
export async function pressed(scope: PushScope, on: Pressable, action: string): Promise<void> {
  const kept = on.data as Kept;
  on.close();
  if (action === "less") await less(scope, kept.told);
  else if (action === "undo" && kept.undo) await undo(scope, kept.told, kept.undo);
  else await open(scope, kept.told.opens);
}
