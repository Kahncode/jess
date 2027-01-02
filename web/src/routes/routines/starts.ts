// When a routine starts, as it is typed: following your hours, at a time you set, or when something happens, with what
// and only for whom. `scheduleFrom` gives it as the API takes it, or says what is missing.

import type { MadeRoutine, Schedule } from "./data";
import { EVERY_DAY, type Follows, scheduleOf, type TypedTime, typedOf } from "./schedule";

export type StartsOn = Extract<Schedule, { kind: "when_happens" }>["event"];
export type On = StartsOn["on"];
export type Condition = Extract<StartsOn, { on: "condition" }>["condition"];
export type Way = Schedule["kind"];

/** What can be described by hand; a task that gets another status than done (`task_becomes`) and an answer to an email
 * are asked for in a chat. */
export type What =
  "task_done" | "task_becomes" | "task_changes" | "event_ends" | "event_changes" | "replied";

export interface TypedEvent {
  /** null: not chosen yet. */
  on: On | null;
  /** A name, a company, an address or, of a meeting, words of its title. Empty: anyone. */
  who: string;
  /** Only the people of this project. Empty: any. */
  project: string;
  what: What;
  /** The task or the event it is about. Empty: none picked yet. */
  about: string;
  /** The one it has now, which isn't typed again. */
  condition: Condition | null;
}

export interface TypedStart {
  way: Way;
  follows: Follows | null;
  time: TypedTime;
  event: TypedEvent;
}

const NO_EVENT: TypedEvent = {
  on: null,
  who: "",
  project: "",
  what: "task_done",
  about: "",
  condition: null,
};

export const NEW_START: TypedStart = {
  way: "at_time",
  follows: null,
  time: { every: "day:5", days: [], at: "10:00" },
  event: NO_EVENT,
};

function taskWhat(status: Extract<Condition, { kind: "items.status" }>["status"]): What {
  if (status === null) return "task_changes";
  return status === "done" ? "task_done" : "task_becomes";
}

function whatOf(condition: Condition): Pick<TypedEvent, "what" | "about" | "condition"> {
  switch (condition.kind) {
    case "items.status":
      return { what: taskWhat(condition.status), about: condition.item_id, condition };
    case "events.ended":
      return { what: "event_ends", about: condition.event_id, condition };
    case "events.changed":
      return { what: "event_changes", about: condition.event_id, condition };
    case "mail.replied":
      return { what: "replied", about: condition.thread_id, condition };
  }
}

function eventOf(event: StartsOn): TypedEvent {
  if (event.on === "condition") return { ...NO_EVENT, on: event.on, ...whatOf(event.condition) };
  if (event.on === "file_added") return { ...NO_EVENT, on: event.on };
  return { ...NO_EVENT, on: event.on, who: event.who ?? "", project: event.project_id ?? "" };
}

/** The time it has, or one to start from: its next one, as often as it comes now. */
function timeFrom({ schedule, usual_at }: MadeRoutine): TypedTime {
  if (schedule.kind === "at_time") return typedOf(schedule);
  const at = usual_at ? new Date(usual_at) : null;
  const two = (n: number) => String(n).padStart(2, "0");
  const time = at ? `${two(at.getHours())}:${two(at.getMinutes())}` : "09:00";
  if (at && schedule.kind === "follows_hours" && schedule.follows === "work_week_end")
    return { every: `day:${String((at.getDay() + 6) % 7)}`, days: [], at: time };
  if (schedule.kind === "follows_hours" && schedule.follows === "quarter_end")
    return { every: `quarter:${String(at ? (at.getDay() + 6) % 7 : 0)}`, days: [], at: time };
  return { every: "all", days: EVERY_DAY, at: time };
}

/** As it is now, to change from. */
export function typedStart(routine: MadeRoutine): TypedStart {
  const { schedule } = routine;
  return {
    way: schedule.kind,
    follows: schedule.kind === "follows_hours" ? schedule.follows : null,
    time: timeFrom(routine),
    event: schedule.kind === "when_happens" ? eventOf(schedule.event) : NO_EVENT,
  };
}

/** Whether leaving would lose something. Which of your hours it follows is saved as it is chosen. */
export function isUnsaved(typed: TypedStart, saved: TypedStart): boolean {
  const kept = ({ way, time, event }: TypedStart) =>
    JSON.stringify([way === "follows_hours" ? saved.way : way, time, event]);
  return kept(typed) !== kept(saved);
}

function conditionFrom({ what, about, condition }: TypedEvent): Condition | null {
  if (!about) return null;
  switch (what) {
    case "task_done":
      return { kind: "items.status", item_id: about, status: "done" };
    case "task_becomes":
      return condition?.kind === "items.status" ? { ...condition, item_id: about } : null;
    case "task_changes":
      return { kind: "items.status", item_id: about, status: null };
    case "event_ends":
      return { kind: "events.ended", event_id: about };
    case "event_changes":
      return { kind: "events.changed", event_id: about };
    case "replied":
      return condition?.kind === "mail.replied" ? condition : null;
  }
}

function eventFrom(typed: TypedEvent): StartsOn | string {
  const { on, project } = typed;
  const who = typed.who.trim();
  if (on === null) return "Choose what starts it.";
  if (on === "file_added") return { on };
  if (on === "condition") {
    const condition = conditionFrom(typed);
    return condition ? { on, condition } : "Pick which one.";
  }
  if (who.length === 1) return "Give at least two letters of the name, or leave it empty.";
  return { on, who: who || null, project_id: project || null };
}

/** As the API takes it, or what is missing from it. */
export function scheduleFrom({ way, follows, time, event }: TypedStart): Schedule | string {
  if (way === "follows_hours")
    return follows ? { kind: way, follows } : "Choose which of your hours it follows.";
  if (way === "at_time") return scheduleOf(time) ?? "Choose at least one day, and a time.";
  const starts = eventFrom(event);
  return typeof starts === "string" ? starts : { kind: way, event: starts };
}
