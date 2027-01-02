// What a timeline's address holds: the space and the project shown, how many days across, and the item open.

import { type ProjectsSearch, parseSearch as parseProjects } from "../search";

export const SCALES = [
  { id: "2w", label: "2 weeks" },
  { id: "5w", label: "5 weeks" },
  { id: "3m", label: "3 months" },
] as const;
export type Scale = (typeof SCALES)[number]["id"];

export interface TimelineSearch extends Pick<ProjectsSearch, "space" | "project" | "open"> {
  /** Left out for five weeks. */
  scale?: Exclude<Scale, "5w"> | undefined;
}

/** The search of an address, with anything it doesn't know left out. */
export function parseSearch(raw: Record<string, unknown>): TimelineSearch {
  const { space, project, open } = parseProjects(raw);
  const scale = raw.scale === "2w" || raw.scale === "3m" ? raw.scale : undefined;
  return {
    ...(space && { space }),
    ...(project && { project }),
    ...(scale && { scale }),
    ...(open && { open }),
  };
}
