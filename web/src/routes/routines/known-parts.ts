// The parts there are to pick: what Jess does already, and its scripts and skills in use, each with what it is given.

import { useQuery } from "@tanstack/react-query";

import { pageOf, scriptsQuery, skillsQuery, titleOf } from "@/routes/library/data";
import { builtInQuery, type Part } from "./data";
import { type Fields, fieldsOf, type Settings } from "./typed-settings";

/** One with settings, which isn't in your words. */
export type SetPart = Exclude<Part, { type: "own" }>;

export interface Known {
  /** Of the kind, the script or the skill. */
  key: string;
  type: SetPart["type"];
  name: string;
  /** What it does. */
  about: string;
  part: SetPart;
  fields: Fields;
}

export const keyOf = (part: SetPart): string =>
  `${part.type}:${part.type === "built_in" ? part.kind : part.type === "script" ? part.script : part.skill}`;

/** Its page in the Brain. null: it has none. */
export function brainPageOf(part: Part): string | null {
  if (part.type === "script") return pageOf("script", part.script);
  return part.type === "skill" ? pageOf("skill", part.skill) : null;
}

export function nameOf(part: Part, known: readonly Known[]): string {
  if (part.type === "own") return part.name;
  if (part.type === "script") return titleOf(part.script);
  if (part.type === "skill") return titleOf(part.skill);
  return known.find(({ key }) => key === keyOf(part))?.name ?? part.kind;
}

export const withSettings = (part: SetPart, settings: Settings): SetPart => ({ ...part, settings });

const of = (part: SetPart, name: string, about: string, fields: Fields): Known => ({
  key: keyOf(part),
  type: part.type,
  name,
  about,
  part,
  fields,
});

export function useKnownParts(): Known[] {
  const { data: builtIn = [] } = useQuery(builtInQuery);
  const { data: skills = [] } = useQuery(skillsQuery);
  const { data: scripts = [] } = useQuery(scriptsQuery);
  return [
    ...builtIn.map(({ kind, label, about, settings }) =>
      of({ type: "built_in", kind, settings: {} }, label, about, fieldsOf(settings)),
    ),
    // One added by hand that never passed has no words of what it does
    ...skills
      .filter(({ description }) => description)
      .map(({ name, description }) =>
        of(
          { type: "skill", skill: name, settings: {} },
          titleOf(name),
          description,
          fieldsOf(null),
        ),
      ),
    ...scripts
      .filter((script) => script.in_use)
      .map(({ name, description, takes }) =>
        of(
          { type: "script", script: name, settings: {} },
          titleOf(name),
          description,
          fieldsOf(takes),
        ),
      ),
  ];
}
