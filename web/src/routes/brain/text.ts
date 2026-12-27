// A page's text (docs/as-built/brain.md, A page): its file header, which is never edited here, and its body without the
// lists shown beside it. What a section holds beside its list is always kept: nothing of the text is hidden.

const HEADING = /^ {0,3}(#{1,6})[ \t]+(.*)$/;
const ENTRY = /^[-*+][ \t]+\S/;
const FENCE = /^ {0,3}(`{3,}|~{3,})/;
const LINK_ALONE = /^[-*+][ \t]+\[\[[^[\]\n]+\]\]\s*$/;
const LISTED = new Set(["facts", "links", "history"]);

/** The file's header, between its two `---`, and the text after it. */
export function splitHeader(text: string): { header: string; body: string } {
  const lines = text.match(/[^\n]*\n|[^\n]+$/g) ?? [];
  if (lines[0]?.replace("\uFEFF", "").trimEnd() !== "---") return { header: "", body: text };
  const end = lines.findIndex((line, i) => i > 0 && line.trimEnd() === "---");
  if (end < 0) return { header: "", body: text };
  return { header: lines.slice(0, end + 1).join(""), body: lines.slice(end + 1).join("") };
}

/** The whole file again, its line breaks as they were: a field on screen turns them all into `\n`. */
export function withHeader(before: string, body: string): string {
  const { header } = splitHeader(before);
  const typed = before.includes("\r\n") ? body.replace(/\r?\n/g, "\r\n") : body;
  const joined = header && !header.endsWith("\n") ? `${header}\n` : header;
  return joined + typed;
}

/** An entry of the history, and the day it ends with: "First quote sent, 2026-10-20". One that isn't a day stays text. */
export function splitDay(entry: string): { said: string; on: string | null } {
  const [, said, on] = /^(.*\S),\s*(\d{4}-\d{2}-\d{2})$/.exec(entry) ?? [];
  if (!said || !on) return { said: entry, on: null };
  // `Date` takes 31 February as a day of March
  const day = new Date(`${on}T12:00:00Z`);
  const isDay = !Number.isNaN(day.getTime()) && day.toISOString().startsWith(on);
  return isDay ? { said, on } : { said: entry, on: null };
}

/** Whether the list line is shown elsewhere: a fact and an entry of the history always, of the links only a link alone. */
const isShown = (section: string, line: string) =>
  section === "links" ? LINK_ALONE.test(line) : ENTRY.test(line);

/** The text to read: without the header, nor the facts, links and history that the page lists apart. */
export function readable(text: string): string {
  const kept: string[] = [];
  let section: { name: string; level: number } | null = null;
  let fence: string | null = null;
  let within = false;
  for (const line of splitHeader(text).body.replace("\uFEFF", "").split(/\r?\n/)) {
    const mark = FENCE.exec(line)?.[1];
    if (fence !== null) {
      if (mark?.startsWith(fence) && line.trim() === mark) fence = null;
      kept.push(line);
      continue;
    }
    // Indented under an entry shown elsewhere: part of it
    if (within && line.trim() && /^[ \t]/.test(line)) continue;
    within = false;
    if (mark) fence = mark;
    const heading = HEADING.exec(line);
    if (heading) {
      const level = heading[1]?.length ?? 0;
      const name = (heading[2] ?? "").replace(/[# \t]+$/, "").toLowerCase();
      if (section && level <= section.level) section = null;
      if (LISTED.has(name)) {
        section = { name, level };
        continue;
      }
    } else if (section && isShown(section.name, line)) {
      within = true;
      continue;
    }
    kept.push(line);
  }
  return kept.join("\n").trim();
}
