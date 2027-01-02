// What a Week address holds: its tab, the day it shows, or the week around it, the event, block or objective open, and
// the view with its filter, as the list's (routes/views/filter.ts).

import { parseView, type ViewAddress } from "@/routes/views/filter";

export interface WeekSearch extends ViewAddress {
  /** Left out: the calendar. */
  tab?: "objectives" | undefined;
  /** YYYY-MM-DD. Left out: today, also once tomorrow comes. */
  day?: string | undefined;
  open?: string | undefined;
}

function dayOf(value: unknown): string | undefined {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return undefined;
  const at = Date.parse(`${value}T00:00:00Z`);
  // 2027-02-31 is no day, though some browsers read it as one
  return !Number.isNaN(at) && new Date(at).toISOString().startsWith(value) ? value : undefined;
}

/** The search of an address, with anything it doesn't know left out. */
export function parseSearch(raw: Record<string, unknown>): WeekSearch {
  const day = dayOf(raw.day);
  const open = typeof raw.open === "string" && raw.open.length <= 100 ? raw.open : undefined;
  const tab = raw.tab === "objectives" ? raw.tab : undefined;
  return { ...parseView(raw), ...(tab && { tab }), ...(day && { day }), ...(open && { open }) };
}
