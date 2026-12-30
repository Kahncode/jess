// Skills and Scripts, in the Brain's tree after its folders: every one in use, and each new one that waits for you.

import { useQuery } from "@tanstack/react-query";

import {
  type Draft,
  draftsQuery,
  type Learned,
  pageOf,
  scriptsQuery,
  skillsQuery,
  titleOf,
} from "./data";

export interface LearnedFolder {
  path: string;
  name: string;
  count: number;
  pages: { path: string; name: string; note?: string | undefined }[];
}

function folderOfKind(
  kind: Learned,
  names: readonly string[],
  drafts: readonly Draft[],
): LearnedFolder {
  const waiting = new Set(
    drafts.filter((each) => each.kind === kind).flatMap(({ names }) => names),
  );
  const all = [...new Set([...names, ...waiting])].sort((a, b) => a.localeCompare(b));
  return {
    path: kind === "skill" ? "skills" : "scripts",
    name: kind === "skill" ? "Skills" : "Scripts",
    count: names.length,
    pages: all.map((name) => ({
      path: pageOf(kind, name),
      name: titleOf(name),
      note: waiting.has(name) ? "waits for you" : undefined,
    })),
  };
}

export function useLearnedFolders(): LearnedFolder[] {
  const { data: skills } = useQuery(skillsQuery);
  const { data: scripts } = useQuery(scriptsQuery);
  const { data: drafts = [] } = useQuery(draftsQuery);
  const namesOf = (all: readonly { name: string }[] = []) => all.map(({ name }) => name);
  return [
    folderOfKind("skill", namesOf(skills), drafts),
    folderOfKind("script", namesOf(scripts), drafts),
  ].filter(({ pages }) => pages.length);
}
