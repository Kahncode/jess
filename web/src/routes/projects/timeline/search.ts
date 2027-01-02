// What a timeline's address holds: the view with its filter and the item open, as the list's, and how many days across.

import { type ProjectsSearch, parseSearch as parseProjects } from "../search";

export const SCALES = [
  { id: "2w", label: "2 weeks" },
  { id: "5w", label: "5 weeks" },
  { id: "3m", label: "3 months" },
] as const;
export type Scale = (typeof SCALES)[number]["id"];

export interface TimelineSearch extends ProjectsSearch {
  /** Left out for five weeks. */
  scale?: Exclude<Scale, "5w"> | undefined;
}

/** The search of an address, with anything it doesn't know left out. */
export function parseSearch(raw: Record<string, unknown>): TimelineSearch {
  const scale = raw.scale === "2w" || raw.scale === "3m" ? raw.scale : undefined;
  return { ...parseProjects(raw), ...(scale && { scale }) };
}
