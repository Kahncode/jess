// A notification as Jess sends it (tech §3.12): to this device's browser, or on the live stream to show in the app. What
// comes is checked before it is used: its words are only ever text, and what it opens is only ever a page of the app.

import { returnTo } from "@/lib/return-to";

export interface Told {
  id: string;
  title: string;
  /** Why now; when several came at once, one a line. */
  body: string;
  /** The page of the app it opens. */
  opens: string;
  /** The notifications "Less of this" on it is said of; none: it isn't offered. */
  less: string[];
}

export const LESS_PATH = "/api/notifications/less";

const text = (value: unknown) => (typeof value === "string" ? value : "");

/** The notification in this JSON, or null when it isn't one. */
export function toldOf(json: string): Told | null {
  let value: unknown;
  try {
    value = JSON.parse(json);
  } catch {
    return null;
  }
  const { id, title, body, opens, less } = (value ?? {}) as Record<string, unknown>;
  if (!text(id) || !text(title)) return null;
  return {
    id: text(id),
    title: text(title),
    body: text(body),
    opens: returnTo(opens),
    less: Array.isArray(less) ? less.map(text).filter(Boolean) : [],
  };
}
