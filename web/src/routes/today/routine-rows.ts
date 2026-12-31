// What a row of the brief or the wrap says and opens (features §10). Its words may be someone else's: they are only
// ever text. Its address is made here, from what it is about.

import type { IconName } from "@/components/actions";
import type { Formatter } from "@/lib/format";
import { spokenWhen, timeOrWhen } from "@/routes/inbox/time-words";
import { dueDay, length } from "@/routes/projects/words";
import type { PartRow, RoutineRun, ShownPart } from "@/routes/routines/runs";
import type { RowProps } from "./parts";

// Notes that end on their time: "Moved to tomorrow 10:00"
const LEADS = new Set(["Moved to", "Next planned", "To chase since"]);
const MINUTE = 60_000;

const lower = (day: string) => (/^(Today|Tomorrow|Yesterday)$/.test(day) ? day.toLowerCase() : day);

/** "14:30", "09:00, 2 h 30", or its day alone. */
function whenOf(format: Formatter, { at, ends_at: ends, on }: PartRow): string | undefined {
  if (!at) return on ? dueDay(format, on) : undefined;
  const minutes = ends ? Math.round((Date.parse(ends) - Date.parse(at)) / MINUTE) : 0;
  const when = timeOrWhen(format, at);
  return minutes > 0 ? `${when}, ${length(minutes)}` : when;
}

export function wordsOf(format: Formatter, row: PartRow): RowProps {
  const { text: title, note, at, on, due } = row;
  if (note && LEADS.has(note) && (at ?? on)) {
    const when = at ? spokenWhen(format, at) : lower(dueDay(format, on ?? ""));
    return { title, note: `${note} ${when}` };
  }
  const when = whenOf(format, row);
  if (!due) return { title, note: note ?? undefined, right: when };
  // Its due date has the end of the row: its time goes with what it is
  const said = [note, when].filter(Boolean).join(", ");
  return { title, note: said || undefined, right: `Due ${lower(dueDay(format, due))}` };
}

/** What it opens in the app; nothing for an email, which is in the mailbox. */
export function addressOf(format: Formatter, { link, at }: PartRow): string | undefined {
  if (!link) return undefined;
  const id = encodeURIComponent(link.id);
  switch (link.to) {
    case "item":
      return `/projects/${id}`;
    case "event":
      return at ? `/week?day=${format.dayKey(at)}&open=${id}` : "/week";
    case "decision":
      return `/inbox?open=${id}`;
    case "chat":
      return `/chats?open=${id}`;
    case "page":
      return `/brain?open=${id}`;
    case "email":
      return undefined;
  }
}

const ICONS: Record<string, IconName> = {
  "brief.answers": "mail",
  "brief.waiting": "clock",
  "brief.coming": "warn",
};

export function iconOf({ kind }: ShownPart, { note }: PartRow): IconName | undefined {
  if (kind !== "brief.since") return ICONS[kind ?? ""];
  if (note === "Done by me") return "check";
  return note === "New" ? "plus" : "right";
}

/** Whether a part has something to show. One with nothing to say isn't there. */
export const isThere = ({ state, rows, text }: ShownPart) =>
  state !== "nothing" && (state !== "shown" || rows.length > 0 || Boolean(text));

/** All it says, to be read aloud: its first lines, then each part. */
export function toRead(
  format: Formatter,
  lines: readonly string[] | null,
  parts: readonly ShownPart[],
): string {
  const said = parts.flatMap(({ name, rows, text }) => {
    if (!rows.length && !text) return [];
    const each = rows.map((row) => {
      const { title, note, right } = wordsOf(format, row);
      return [title, note, right].filter(Boolean).join(", ");
    });
    return [name, ...each, ...(text ? [text] : [])];
  });
  return [...(lines ?? []), ...said].join("\n");
}

export const partOf = (run: RoutineRun, kind: string) =>
  run.parts.find((part) => part.kind === kind);
