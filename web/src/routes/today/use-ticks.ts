// Ticking and adding, in your day: each shows at once, and goes through the undo line. Unticking undoes the change that
// finished the task, which also gives back its time.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api } from "@/api/client";
import { useFinish } from "@/routes/projects/use-finish";
import { spacesQuery } from "@/shell/queries";
import { useSpace } from "@/shell/space";
import { useUndo, useWrite } from "@/shell/undo-context";
import { type DayRead, type DayTask, dayKey } from "./data";

export function useTicks(day: string, zone: string) {
  const queryClient = useQueryClient();
  const finish = useFinish();
  const undo = useUndo();
  // A task whose tick is on its way takes no other: its undo isn't known yet
  const going = useRef(new Set<string>());
  // Those of them Jess answered, not read again yet
  const answered = useRef(new Set<string>());

  const show = (task: DayTask, done: boolean) => {
    // Finished, all its times are; a repeating one, this time alone
    const same = (each: DayTask) =>
      each.id === task.id || (!task.occurrence && each.item_id === task.item_id);
    queryClient.setQueryData<DayRead>(dayKey(day, zone), (was) => {
      if (!was) return was;
      const tasks = was.view.tasks.map((each) => (same(each) ? { ...each, done } : each));
      return { ...was, view: { ...was.view, tasks } };
    });
  };
  const send = async (task: DayTask) => {
    const item = { id: task.item_id, occurrence: task.occurrence };
    if (!task.done) await finish.finish(item);
    else if (task.finished_by) await undo(task.finished_by);
    else await finish.toggle({ ...item, status: "done" });
  };
  /** As Jess has it, once no tick is on its way: a day read before one is applied would show it undone. */
  const readAgain = async () => {
    const settled = () => answered.current.size === going.current.size;
    if (!settled()) return;
    await queryClient.invalidateQueries({ queryKey: ["day"] });
    // Another began meanwhile: it reads the day again after it
    if (!settled()) return;
    going.current.clear();
    answered.current.clear();
  };
  const toggle = async (task: DayTask) => {
    if (going.current.has(task.item_id)) return;
    going.current.add(task.item_id);
    try {
      await queryClient.cancelQueries({ queryKey: dayKey(day, zone) });
      show(task, !task.done);
      await send(task);
    } finally {
      // Also when it was refused, or asked first
      answered.current.add(task.item_id);
      await readAgain();
    }
  };
  return { finish, toggle };
}

/** Adding a task to the day, from its name: in the space chosen on this device, else the first. */
export function useAddToDay(day: string) {
  const queryClient = useQueryClient();
  const write = useWrite();
  const chosen = useSpace();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [failed, setFailed] = useState<string | null>(null);
  const space = chosen ?? spaces[0]?.id;

  const add = async (title: string) => {
    if (!space) return;
    setFailed(null);
    const body = { title, body: "", preset: "task" as const, space_id: space };
    try {
      await write((init) =>
        api.POST("/api/days/{day}/tasks", { params: { path: { day } }, body, ...init }),
      );
    } catch {
      setFailed(title);
    }
    void queryClient.invalidateQueries({ queryKey: ["day"] });
    void queryClient.invalidateQueries({ queryKey: ["items"] });
  };
  return { add, failed, ready: space !== undefined };
}
