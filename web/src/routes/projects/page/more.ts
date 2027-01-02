// The More menu of a page (plan-item-1-more.js) and what it opens under the page's buttons: waiting on someone,
// repeating and reminding, the place, when it can happen, who it is with, what blocks it, the labels, moving, moving one time, and the question before finishing a project
// with open tasks.

import { useState } from "react";

import type { ThisWeek } from "@/routes/week/objectives/this-week";
import type { Detail } from "../data";
import type { IconName } from "@/components/actions";
import type { Choice, Entry } from "../menu";
import type { Occurrence } from "../repeats";
import { OPEN } from "../statuses";
import type { Finish } from "../use-finish";
import { refusedWords } from "./refused";
import { canSplit, type Split } from "./split";
import { type ItemWrites, useItemWrites } from "../writes";

export type Panel =
  | "wait"
  | "repeat"
  | "remind"
  | "labels"
  | "move"
  | "move-one"
  | "place"
  | "can-happen"
  | "people"
  | "blocked"
  | "measure"
  | null;

export interface More {
  panel: Panel;
  setPanel: (panel: Panel) => void;
  /** The time Move this one opens on. */
  moving: Occurrence | null;
  moveOne: (occurrence: Occurrence) => void;
  adding: boolean;
  setAdding: (adding: boolean) => void;
  failed: string | null;
  /** Run a write; a refusal shows under the buttons. */
  run: (write: (writes: ItemWrites) => Promise<unknown>) => void;
}

export function useMore(): More {
  const writes = useItemWrites();
  const [panel, setPanel] = useState<Panel>(null);
  const [moving, setMoving] = useState<Occurrence | null>(null);
  const [adding, setAdding] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const run = (write: (w: ItemWrites) => Promise<unknown>) => {
    setFailed(null);
    write(writes).catch((error: unknown) => {
      setFailed(refusedWords(error));
    });
  };
  const moveOne = (occurrence: Occurrence) => {
    setMoving(occurrence);
    setPanel("move-one");
  };
  return { panel, setPanel, moving, moveOne, adding, setAdding, failed, run };
}

export const KIND_WORD = {
  task: "task",
  project: "project",
  goal: "goal",
  objective: "goal",
  follow_up: "follow-up",
} as const;

const choice = (key: string, label: string, icon: IconName, onChoose: () => void): Choice => ({
  key,
  label,
  icon,
  onChoose,
});

/** An objective for this week, or not one any more. */
function weekEntry(item: Detail, more: More, week: ThisWeek): Choice | false {
  if (!OPEN.includes(item.status) || (item.preset !== "task" && item.preset !== "project"))
    return false;
  const { chosen, choose, remove } = week;
  return chosen
    ? choice("not-this-week", "Not this week", "clock", () => {
        more.run(remove);
      })
    : choice("this-week", "Do it this week", "cal", () => {
        more.run(choose);
      });
}

/** Finishing, opening again, waiting, setting aside: what changes where it is in its life. */
function lifeEntries(
  item: Detail,
  more: More,
  finish: Finish,
): Record<"head" | "tail", (Choice | false)[]> {
  const { run, setPanel } = more;
  const open = OPEN.includes(item.status);
  const waiting = item.status === "waiting";
  const reopen = () => {
    run((w) => w.reopen(item.id));
  };
  const head = [
    item.preset !== "task" &&
      open &&
      choice(
        "finish",
        `Finish the ${KIND_WORD[item.preset]}`,
        "check",
        () => void finish.finish(item),
      ),
    !open && choice("reopen", "Open it again", "undo", reopen),
    open &&
      item.preset !== "goal" &&
      choice("wait", waiting ? "Change the wait" : "Wait for someone", "clock", () => {
        setPanel("wait");
      }),
    waiting && choice("unwait", "Stop waiting", "close", reopen),
  ];
  const tail = [
    open &&
      item.status !== "paused" &&
      choice("aside", "Set aside", "pause", () => {
        run((w) => w.setAside(item.id));
      }),
    item.status === "paused" && choice("resume", "Take it up again", "play", reopen),
  ];
  return { head, tail };
}

/** What Jess says when it can happen for: a task or a project. */
export const hasHours = ({ preset }: Pick<Detail, "preset">) =>
  preset === "task" || preset === "project";

/** Repeating, on a task or a project; reminding, where it happens and who it is with, on a task; what blocks it. */
function timeEntries(item: Detail, more: More): (Choice | false)[] {
  const open = OPEN.includes(item.status);
  return [
    open &&
      hasHours(item) &&
      choice("repeat", "Repeat", "repeat", () => {
        more.setPanel("repeat");
      }),
    open &&
      item.preset === "task" &&
      choice("remind", "Remind me", "bell", () => {
        more.setPanel("remind");
      }),
    open &&
      item.preset === "task" &&
      choice("place", item.place ? "Change the place" : "Choose a place", "pin", () => {
        more.setPanel("place");
      }),
    open &&
      hasHours(item) &&
      choice("can-happen", "When it can happen", "sliders", () => {
        more.setPanel("can-happen");
      }),
    open &&
      item.preset === "task" &&
      choice("people", "Who it is with", "user", () => {
        more.setPanel("people");
      }),
    open &&
      hasHours(item) &&
      choice("blocked", "Blocked by", "right", () => {
        more.setPanel("blocked");
      }),
  ];
}

/** Under it, where it is, its labels. */
function placeEntries(item: Detail, more: More, split: Split): (Choice | false)[] {
  const isTask = item.preset === "task";
  return [
    isTask &&
      OPEN.includes(item.status) &&
      choice("subtask", "Add a subtask", "plus", () => {
        more.setAdding(true);
      }),
    canSplit(item) &&
      !split.busy &&
      choice("split", "Split it into steps", "list", () => {
        split.start(item.id);
      }),
    choice(
      "move",
      isTask || item.parent ? "Move to another project" : "Move to another space",
      "folder",
      () => {
        more.setPanel("move");
      },
    ),
    choice("labels", "Labels", "list", () => {
      more.setPanel("labels");
    }),
  ];
}

/** What the menu offers for this item, as it is now. */
export function moreEntries(
  item: Detail,
  more: More,
  finish: Finish,
  week: ThisWeek,
  split: Split,
): Entry[] {
  const { run } = more;
  if (item.status === "dropped")
    return [
      choice("back", "Bring it back", "undo", () => {
        run((w) => w.bringBack(item.id));
      }),
    ];
  const life = lifeEntries(item, more, finish);
  const entries: (Entry | false)[] = [
    ...life.head,
    ...timeEntries(item, more),
    weekEntry(item, more, week),
    ...placeEntries(item, more, split),
    ...life.tail,
    "line",
    choice("drop", "Drop it", "trash", () => {
      run((w) => w.drop(item.id));
    }),
  ];
  return entries.filter((entry): entry is Entry => entry !== false);
}
