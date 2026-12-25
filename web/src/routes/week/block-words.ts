// Why a block is where it is (features §7), in sentences filled in from the plan's own reasons.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { dueDay } from "@/routes/projects/words";
import type { CanHappen } from "@/routes/projects/when/data";
import { listed } from "@/routes/projects/when/words";
import type { Block } from "./data";

export type BlockPlace = Schemas["BlockPlace"];

function reason(place: BlockPlace, due: string | null, format: Formatter, now: Date): string {
  const by = due && dueDay(format, due, now);
  switch (place.why) {
    case "overdue":
      return "It is overdue, so it goes before the rest.";
    case "due":
      return by ? `It is due ${by}, and it wouldn't be done in time later.` : "It is due soon.";
    case "carried_over":
      return "It is an objective you kept from an earlier week, so I planned it first.";
    case "objective":
      return "It is one of this week's objectives, so I planned it before the rest.";
    case "needed_first":
      return "Work that matters more waits for it.";
    case "priority":
      return "It has the first time that was free, by its priority.";
    default:
      return "It fits here, and nothing else needs this time.";
  }
}

const quoted = (items: BlockPlace["after"]) => listed(items.map(({ title }) => `"${title}"`));

/** Its reason, then what waits for it, what it comes after, and its hours when you chose them. */
export function whyHere(
  block: Block,
  { place, due, hours }: { place: BlockPlace; due: string | null; hours: CanHappen | undefined },
  format: Formatter,
  now: Date,
): string {
  if (block.pinned) return "You put it here. A replan leaves it alone until you unpin it.";
  const said = [reason(place, due, format, now)];
  const next = place.needed_by.find((each) => each.starts_at) ?? place.needed_by[0];
  if (next) {
    const at = next.starts_at ? ` on ${format.weekday(next.starts_at)}` : "";
    said.push(`"${next.title}" needs it${at}.`);
  }
  if (place.after.length) said.push(`It comes after ${quoted(place.after)}.`);
  const windows = hours?.windows.said_by ? hours.windows.windows.map(({ name }) => name) : [];
  if (windows.length) said.push(`It goes in your hours for ${listed(windows)}.`);
  if (place.late) said.push("It ends after its due date.");
  return said.join(" ");
}
