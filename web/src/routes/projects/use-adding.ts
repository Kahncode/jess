// What the form to add by hand holds, and adding it.

import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { spacesQuery } from "@/shell/queries";
import { type MeasureDraft, measureOf, problemOf } from "./goals/measure-draft";
import { useGoalWrites } from "./goals/writes";
import { type NewItem, useItemWrites } from "./writes";

export const KINDS = [
  { id: "task", label: "Task" },
  { id: "project", label: "Project" },
  { id: "goal", label: "Goal" },
] as const;
export type Kind = (typeof KINDS)[number]["id"];

export interface Place {
  project: string | null;
  space: string | null;
}

/** Where an item goes when no space was chosen, waiting for the spaces while they load. */
async function firstSpace(queryClient: QueryClient): Promise<string> {
  const [first] = await queryClient.query({ ...spacesQuery, staleTime: "static" });
  if (!first) throw new Error("There is no space to add to");
  return first.id;
}

export interface Draft {
  name: string;
  kind: Kind;
  place: Place;
  due: string;
  takes: number | null;
  /** How a goal is measured. Null: Jess asks. */
  measure: MeasureDraft | null;
}

/**
 * What the form holds, and adding it: the name empties at once, and the write goes on without it, once the spaces are
 * there. What fails comes back into the form, unless the next one is being written, and is named in `failed`.
 */
export function useAdding(project: string | undefined, space: string | null) {
  const writes = useItemWrites();
  const goals = useGoalWrites();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<Draft>({
    name: "",
    kind: "task",
    place: { project: project ?? null, space },
    due: "",
    takes: null,
    measure: null,
  });
  const [failed, setFailed] = useState<readonly string[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const create = async (title: string, { kind, place, due, takes, measure: wanted }: Draft) => {
    const inProject = kind === "task" ? place.project : null;
    const where = inProject
      ? { parent_id: inProject }
      : { space_id: place.space ?? (await firstSpace(queryClient)) };
    const body: NewItem = {
      title,
      body: "",
      preset: kind,
      ...where,
      ...(due ? { due } : {}),
      ...(takes && kind === "task" ? { estimate_min: takes } : {}),
    };
    const made = await writes.create(body);
    const measure = kind === "goal" && wanted ? measureOf(wanted) : null;
    if (measure)
      await goals.setMeasure(made.value.id, measure).catch(() => {
        setProblem(`I added "${title}", but couldn't set its measure. Set it on its page.`);
      });
  };
  const add = (event: SubmitEvent) => {
    event.preventDefault();
    const title = draft.name.trim();
    if (!title) return;
    const wrong = draft.kind === "goal" && draft.measure ? problemOf(draft.measure) : null;
    setProblem(wrong);
    if (wrong) return;
    setDraft({ ...draft, name: "", due: "", takes: null, measure: null });
    setFailed((names) => names.filter((name) => name !== title));
    create(title, draft).catch(() => {
      setDraft((now) => (now.name ? now : draft));
      setFailed((names) => [...names, title]);
    });
  };
  return { draft, setDraft, failed, problem, add };
}
