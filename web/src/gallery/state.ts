import type { Item } from "@/components/item";

/** The items with one ticked or unticked: the new state, at once. */
export const toggle = (items: Item[], id: string): Item[] =>
  items.map((item) =>
    item.id === id ? { ...item, state: item.state === "done" ? "open" : "done" } : item,
  );
