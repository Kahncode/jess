// What the words of a sorted note are written from: your projects and spaces, and what is planned this week.

import { useQuery } from "@tanstack/react-query";

import { itemsQuery } from "@/routes/projects/data";
import { weekOf, weekQuery } from "@/routes/week/data";
import type { Around } from "@/shell/adding/words";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

export function useAround(): Around {
  const format = useFormat();
  const { data: items = [] } = useQuery(itemsQuery(false));
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [first = ""] = weekOf(format.dayKey(new Date()), format.firstDayOfWeek());
  const { data: week } = useQuery(weekQuery(first));
  const plannedAt = (itemId: string) =>
    week?.blocks.find((block) => block.item_id === itemId)?.starts_at ?? undefined;
  return { format, items, spaces, plannedAt };
}
