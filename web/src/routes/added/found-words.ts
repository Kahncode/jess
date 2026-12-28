// The words of what was found in a file or a thread of emails (daily-1-mail.js, What a thread holds): what each thing
// would become, by project, with where it was said.

import type { Formatter } from "@/lib/format";
import { length } from "@/routes/projects/words";
import { foundWords, type Thing } from "@/routes/added/words";
import { isFile, whoSaid } from "@/routes/sources/words";
import type { Around } from "@/shell/adding/words";

const dayOf = (format: Formatter, day: string) => format.day(`${day}T12:00:00`);

/** What it would do: "Changes the task", "Paul promised. I chase Monday", "New task · 5 min". */
export function sourcedWords(thing: Thing, around: Around): string {
  const { reading, passage } = thing;
  const { format } = around;
  if (!reading.source) return foundWords(thing, around);
  if (reading.fact && reading.what === "note")
    return `A fact, ${whoSaid(reading.source.by) ?? "someone"} says so`;
  const { wait, estimate_min: takes, due } = reading;
  const chase = wait?.chase_on ? `. I chase ${dayOf(format, wait.chase_on)}` : "";
  let kind = "New task";
  if (wait) kind = `${wait.who} promised${chase}`;
  else if (reading.owner !== "you") kind = "Work I can do";
  else if (reading.same_as) kind = "Changes the task";
  else if (passage?.topic === "you_promised") kind = "You promised";
  return [kind, takes ? length(takes) : null, due && !wait ? `due ${dayOf(format, due)}` : null]
    .filter(Boolean)
    .join(" · ");
}

/** Over the passages it all comes from. */
export const saidTitle = (things: readonly Thing[]) =>
  things.some(({ passage }) => passage && isFile(passage)) ? "From the file" : "From the emails";

export interface ByProject {
  id: string;
  /** Left out when they are all in the same place, which has no name. */
  label?: string | undefined;
  things: Thing[];
}

const ALONE = "";

/** By project, in the order they were said; those of none last. */
export function byProject(things: readonly Thing[], { items }: Around): ByProject[] {
  const groups = new Map<string, ByProject>();
  for (const thing of things) {
    const { project_id: id, reading } = thing;
    const label = id ? items.find((item) => item.id === id)?.title : reading.new_project;
    const key = id ?? reading.new_project ?? ALONE;
    const group = groups.get(key) ?? { id: key, label: label ?? "No project", things: [] };
    group.things.push(thing);
    groups.set(key, group);
  }
  const alone = groups.get(ALONE);
  if (alone) {
    groups.delete(ALONE);
    groups.set(ALONE, groups.size ? alone : { ...alone, label: undefined });
  }
  return [...groups.values()];
}
