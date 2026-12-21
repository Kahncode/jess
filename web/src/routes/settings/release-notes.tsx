// A release's notes, written by the Release workflow as plain text: a heading line ("Features"), then its entries, each
// starting with "- ". Shown as text, never as Markdown or HTML.

import type { ReactNode } from "react";

/** The notes' headings as small lines, and each run of entries as a list. */
export function ReleaseNotes({ text }: { text: string }) {
  const parts: ReactNode[] = [];
  let entries: string[] = [];
  const endList = () => {
    if (!entries.length) return;
    parts.push(
      <ul key={parts.length} className="news">
        {entries.map((entry, i) => (
          <li key={i}>{entry}</li>
        ))}
      </ul>,
    );
    entries = [];
  };
  for (const line of text.split("\n").map((each) => each.trim())) {
    if (line.startsWith("- ")) {
      entries.push(line.slice(2));
      continue;
    }
    endList();
    if (line)
      parts.push(
        <p key={parts.length} className="small muted">
          {line}
        </p>,
      );
  }
  endList();
  return <div className="grid gap-2">{parts}</div>;
}
