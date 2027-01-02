// What the week's filter finds: the same items as in the list. The rest is faded, never hidden, as it takes its time all
// the same.

import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { type Item, itemsQuery } from "@/routes/projects/data";
import { endOfMonth, type Filter, finder, isSet } from "@/routes/views/filter";
import type { View } from "@/routes/views/use-view";
import { useFormat } from "@/shell/format";
import type { Entry } from "./arrange";

/**
 * The entries to fade, by their ids. An event of Google is no task: only its account's space can match, and only the
 * spaces time off is for. A trip to or from an appointment goes with what it is for, and a trip of yours with its
 * project.
 */
export function fadedOf(
  entries: readonly Entry[],
  filter: Filter,
  finds: (item: string) => boolean,
): ReadonlySet<string> {
  const ofEvents = !isSet(filter, "space");
  const taskOf = new Map(
    entries.flatMap((entry) => (entry.kind === "jess" ? [[entry.id, entry.block.item_id]] : [])),
  );
  const ofBlock = (id: string | null) => {
    const task = taskOf.get(id ?? "");
    return task !== undefined && finds(task);
  };
  const ofEvent = (id: string | null) =>
    ofEvents &&
    entries.some(
      (entry) =>
        entry.kind === "google" && entry.id === id && entry.calendar?.space_id === filter.space,
    );
  const isFound = (entry: Entry) => {
    if (entry.kind === "jess") return finds(entry.block.item_id);
    if (entry.kind === "google") return ofEvent(entry.id);
    if (entry.kind === "ghost") return ofBlock(entry.ghost.block);
    if (entry.kind === "off")
      return ofEvents && entry.off.space_ids.some((id) => id === filter.space);
    if (entry.kind === "away")
      return filter.project === entry.away.project_id || finds(entry.away.project_id);
    return ofBlock(entry.trip.block_id) || ofEvent(entry.trip.event_id);
  };
  return new Set(entries.filter((entry) => !isFound(entry)).map((entry) => entry.id));
}

const NONE: ReadonlySet<string> = new Set();

export function useMatching(view: View, entries: readonly Entry[], today: string) {
  const format = useFormat();
  const { data: items } = useQuery(itemsQuery(view.filter.status === "dropped"));
  const key = JSON.stringify(view.filter);
  const faded = useMemo(() => {
    const filter = JSON.parse(key) as Filter;
    // Nothing is faded until the items are read
    if (!isSet(filter) || !items) return NONE;
    const dates = {
      today,
      monthEnd: endOfMonth(today),
      dayOf: (at: string) => format.dayKey(at),
    };
    const byId = new Map<string, Item>(items.map((item) => [item.id, item]));
    const finds = finder(items, filter, dates);
    return fadedOf(entries, filter, (id) => {
      const item = byId.get(id);
      return item !== undefined && finds(item);
    });
  }, [key, items, entries, today, format]);
  return { items, faded };
}
