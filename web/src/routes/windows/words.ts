// How a range of a day is written: "09:00 to 18:00".

import type { Range } from "@/lib/hours";
import { useFormat } from "@/shell/format";
import type { Formatter } from "@/lib/format";

export const rangeText = (format: Formatter, { from, to }: Range) =>
  `${format.timeOfDay(from)} to ${format.timeOfDay(to)}`;

export function useRangeText() {
  const format = useFormat();
  return (range: Range) => rangeText(format, range);
}
