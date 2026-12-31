// The changes that wait for you on one page, the oldest first.

import { useQuery } from "@tanstack/react-query";

import { type Draft, draftsQuery, type Learned } from "./data";

/** Undefined until they are read. */
export function useWaiting(kind: Learned, name: string): Draft[] | undefined {
  const { data: drafts } = useQuery(draftsQuery);
  return drafts?.filter((each) => each.kind === kind && each.names.includes(name));
}
