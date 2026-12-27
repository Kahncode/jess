// The words of a source (docs/brand/voice.md): how far reading it is, and where something in it was said.

import type { Formatter } from "@/lib/format";
import type { PassageOf, SourceText } from "@/routes/sources/data";

/** Whether it is a file here: a thread stays in the mailbox. */
export const isFile = ({ link }: Pick<PassageOf, "link">) => link.startsWith("/");

export const UNREADABLE = "I can't read this kind of file, so I only keep it.";

/** What Jess is doing with it now; null once there is nothing under way. */
export function doingWords({ state, going_through: through }: SourceText): string | null {
  if (state === "waiting") return "Reading it";
  if (state === "to_check") return "Checking it for orders to me";
  if (state === "ready" && through?.state === "waiting") return "Going through it";
  return null;
}

/** What went wrong, in words, and whether that is reading it or going through it. */
export function failureOf(source: SourceText): { why: string; step: "read" | "go" } | null {
  if (source.state === "failed")
    return { why: source.why ?? "I couldn't read this yet.", step: "read" };
  const through = source.going_through;
  if (through?.state === "failed")
    return { why: through.why ?? "I couldn't go through this yet.", step: "go" };
  return null;
}

/** A label Jess gave a passage, its dates as you write them: "Page 3", "Email 3, 10/12/26". */
export const labelWords = (format: Formatter, label: string) =>
  label.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (day) => format.date(`${day}T12:00:00`));

/** Who said it: "Ada", of "Ada, in the emails The move". Null when nobody can be named. */
export function whoSaid(by: string | undefined): string | null {
  const who = by?.split(/, in the (?:emails|file) /)[0];
  return who && who !== "Someone" ? who : null;
}

/** Where a passage is, short: "Page 3"; "Marta, 10/12/26" in a thread. */
export function placeWords(format: Formatter, passage: PassageOf, by?: string): string {
  const label = labelWords(format, passage.label);
  if (isFile(passage)) return label || "See the passage";
  const who = whoSaid(by);
  return who ? label.replace(/^Email \d+/, who) : label || "See the email";
}

/** Over a passage quoted: its file and where in it, or who wrote it and when. */
export function quotedFrom(format: Formatter, passage: PassageOf, by?: string): string {
  if (!isFile(passage)) return placeWords(format, passage, by);
  return [passage.name, labelWords(format, passage.label)].filter(Boolean).join(", ");
}
