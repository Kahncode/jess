// What a Projects address holds (features §19b): the view with its filter (routes/views/filter.ts), and the item open in
// the pane, so a filtered list can be reloaded and shared.

import { parseView, type ViewAddress } from "@/routes/views/filter";

export interface ProjectsSearch extends ViewAddress {
  /** The item open beside the list. */
  open?: string | undefined;
}

/** The search of an address, with anything it doesn't know left out. */
export function parseSearch(raw: Record<string, unknown>): ProjectsSearch {
  const open = typeof raw.open === "string" && raw.open && raw.open.length <= 100 ? raw.open : null;
  return { ...parseView(raw), ...(open && { open }) };
}
