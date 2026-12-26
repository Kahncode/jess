// The shortcuts of a line you add (features §5, D109): `#` a project, `@` a label, `p1` to `p4` the priority. Each is
// picked from a list, and only what was picked is read: anything else, a date above all, stays in the text as typed.

import type { Schemas } from "@/api/client";

export type Priority = Schemas["Priority"];

export interface Named {
  id: string;
  name: string;
}

/** What you have to choose from. */
export interface Names {
  projects: Named[];
  labels: Named[];
}

export type Pick =
  | { kind: "project"; id: string; name: string }
  | { kind: "label"; id: string; name: string }
  | { kind: "priority"; id: Priority; name: string };

export interface Suggestions {
  /** Where the word being typed starts and ends. */
  start: number;
  end: number;
  picks: Pick[];
  /** What is typed is already the whole of the first one. */
  whole: boolean;
}

const MOST = 6;
const PRIORITIES: [string, Priority, string][] = [
  ["p1", "urgent", "Urgent"],
  ["p2", "high", "High"],
  ["p3", "medium", "Medium"],
  ["p4", "low", "Low"],
];

/** A pick as it stands in the line: "#Home repairs", "@Health", "p1". */
export function written(pick: Pick): string {
  if (pick.kind === "priority") return PRIORITIES.find(([, id]) => id === pick.id)?.[0] ?? "";
  return `${pick.kind === "project" ? "#" : "@"}${pick.name}`;
}

const folded = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** Those whose name, or a word of it, starts with what was typed: the name first. */
function found(names: Named[], typed: string): Named[] {
  const wanted = folded(typed);
  const rank = ({ name }: Named) => {
    const all = folded(name);
    if (all === wanted) return 0;
    if (all.startsWith(wanted)) return 1;
    return all.split(/\s+/).some((word) => word.startsWith(wanted)) ? 2 : 3;
  };
  return names
    .filter((each) => rank(each) < 3)
    .sort((a, b) => rank(a) - rank(b))
    .slice(0, MOST);
}

/** What the word at the caret may be, while it is one of the three; null otherwise. */
export function suggest(text: string, caret: number, names: Names): Suggestions | null {
  const before = text.slice(0, caret);
  const typedPriority = /(?:^|\s)(p[1-4])$/i.exec(before)?.[1]?.toLowerCase();
  const [sure, id, name] = PRIORITIES.find(([short]) => short === typedPriority) ?? [];
  if (sure && id && name) {
    const picks: Pick[] = [{ kind: "priority", id, name }];
    return { start: caret - sure.length, end: caret, picks, whole: true };
  }
  // The last sign that begins a word: names may hold spaces
  const start = before.search(/(?:^|\s)[#@][^#@]*$/);
  if (start < 0) return null;
  const sign = /[#@]/.exec(before.slice(start))?.[0] ?? "#";
  const at = before.indexOf(sign, start);
  const typed = before.slice(at + 1);
  const project = sign === "#";
  const matches = found(project ? names.projects : names.labels, typed);
  const first = matches[0];
  if (!first) return null;
  const kind = project ? "project" : "label";
  return {
    start: at,
    end: caret,
    picks: matches.map((each) => ({ kind, ...each })),
    whole: folded(first.name) === folded(typed),
  };
}

/** The line with this one picked in place of the word being typed, and where the caret then is. */
export function picked(text: string, { start, end }: Suggestions, pick: Pick) {
  const rest = text.slice(end).replace(/^\s/, "");
  const head = `${text.slice(0, start)}${written(pick)} `;
  return { text: head + rest, caret: head.length };
}

export interface Line {
  text: string;
  projectId: string | null;
  labelIds: string[];
  priority: Priority | null;
}

/** Where this pick stands whole in the line, or -1: a longer word that begins with it isn't it. */
function placeOf(text: string, sign: string): number {
  for (let at = text.indexOf(sign); at >= 0; at = text.indexOf(sign, at + 1)) {
    const before = text[at - 1] ?? " ";
    const after = text[at + sign.length] ?? " ";
    if (/\s/.test(before) && /\s/.test(after)) return at;
  }
  return -1;
}

/** The line as it is saved: what was picked and is still in it is taken out and said beside it; the rest is as typed. */
export function readLine(typed: string, picks: readonly Pick[]): Line {
  const line: Line = { text: typed, projectId: null, labelIds: [], priority: null };
  // The longest first: "#Home" is also the start of "#Home repairs"
  const all = [...picks].sort((a, b) => written(b).length - written(a).length);
  const kept = new Set<Pick>();
  for (const pick of all) {
    const at = placeOf(line.text, written(pick));
    if (at < 0) continue;
    kept.add(pick);
    const after = line.text.slice(at + written(pick).length);
    line.text = line.text.slice(0, at) + after.replace(/^\s/, "");
  }
  // In the order picked: the last project and priority win
  for (const pick of picks) {
    if (!kept.has(pick)) continue;
    if (pick.kind === "project") line.projectId = pick.id;
    else if (pick.kind === "priority") line.priority = pick.id;
    else if (!line.labelIds.includes(pick.id)) line.labelIds.push(pick.id);
  }
  line.text = line.text.trim();
  return line;
}
