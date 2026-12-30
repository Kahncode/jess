// How the fake items repeat and remind (items.ts): each item's series and times, and its reminders. Times are local to
// the device the tests run on, as the app reads them.

import type { Schemas } from "@/api/client";

type Repeating = Schemas["Repeating"];
type Occurrence = Schemas["OccurrenceView"];
type Reminder = Schemas["ReminderView"];
type Body = Record<string, unknown>;

/** What a write did: its value and line, or the refusal. */
export type TimeWrite = { value: unknown; summary?: string } | Response;

const local = (day: string, time: string | null) =>
  new Date(`${day}T${time ?? "00:00:00"}`).toISOString();

export function occurrence(id: string, dueOn: string, more: Partial<Occurrence> = {}): Occurrence {
  const dueTime = more.due_time ?? null;
  return {
    id,
    series_id: "series",
    scheduled_on: dueOn,
    scheduled_time: dueTime,
    due_on: dueOn,
    due_time: dueTime,
    due_at: local(dueOn, dueTime),
    earliest: null,
    ideal: null,
    latest: null,
    status: "open",
    exception: null,
    done_at: null,
    ...more,
  };
}

export function series(itemId: string, more: Partial<Schemas["SeriesView"]> = {}) {
  return {
    id: "series",
    item_id: itemId,
    kind: "schedule" as const,
    rule: "FREQ=WEEKLY",
    every: null,
    unit: null,
    starts_on: "2026-12-06",
    times: [] as string[],
    zone_mode: "follows_me" as const,
    time_zone: null,
    if_missed: "still_needed" as const,
    ...more,
  };
}

function reminder(itemId: string, when: Body, made: number): Reminder {
  const condition = when.condition as Body | undefined;
  const at = typeof when.at === "string" && when.kind === "at" ? when.at : null;
  return {
    id: `reminder-${String(made)}`,
    item_id: itemId,
    kind: when.kind as Reminder["kind"],
    at,
    days_before: typeof when.days_before === "number" ? when.days_before : null,
    time_of_day: null,
    condition: condition
      ? {
          id: "condition",
          kind: "items.status",
          item_id: condition.item_id as string,
          status: "done",
          at: null,
          deadline: when.deadline as string,
          fired_at: null,
          fired_by: null,
          waits: { said: "it is done", untrusted: false, unread: false },
        }
      : null,
    snoozed_until: null,
    next_at: at ?? (when.deadline as string | undefined) ?? null,
    said: "I'll remind you, as the fake says.",
    created_at: "2026-12-17T12:00:00Z",
  };
}

export class FakeTimes {
  readonly repeats = new Map<string, Repeating>();
  readonly reminders = new Map<string, Reminder[]>();
  private made = 0;

  repeatOf(itemId: string): Repeating {
    return this.repeats.get(itemId) ?? { series: null, occurrences: [] };
  }

  /** The oldest open time: what its lists show, and what ticking it finishes. */
  currentOf(itemId: string): Occurrence | null {
    const open = this.repeatOf(itemId).occurrences.filter((o) => o.status === "open");
    return open.sort((a, b) => a.due_at.localeCompare(b.due_at))[0] ?? null;
  }

  remindersOf(itemId: string): Reminder[] {
    return this.reminders.get(itemId) ?? [];
  }

  /** Puts everything back as it is now. */
  snapshot(): () => void {
    const repeats = structuredClone([...this.repeats]);
    const reminders = structuredClone([...this.reminders]);
    return () => {
      this.repeats.clear();
      this.reminders.clear();
      for (const [id, one] of repeats) this.repeats.set(id, one);
      for (const [id, list] of reminders) this.reminders.set(id, list);
    };
  }

  /** Ticking a repeating item: its current time is done. Whether it repeats. */
  finish(itemId: string): boolean {
    const current = this.currentOf(itemId);
    if (!current) return false;
    current.status = "done";
    current.done_at = new Date().toISOString();
    return true;
  }

  private find(id: string): Occurrence | undefined {
    return [...this.repeats.values()].flatMap((r) => r.occurrences).find((o) => o.id === id);
  }

  private onOccurrence(id: string, action: string, body: Body): TimeWrite {
    const found = this.find(id);
    if (!found) return new Response(null, { status: 404 });
    if (action === "skip") found.status = "skipped";
    if (action === "move") {
      found.due_on = body.due_on as string;
      found.due_time = (body.due_time as string | null) ?? null;
      found.due_at = local(found.due_on, found.due_time);
      found.exception = "moved";
    }
    return { value: found };
  }

  private onItem(itemId: string, action: string, body: Body): TimeWrite | null {
    if (action === "repeat") {
      const repeat = body.repeat as Body;
      const was = this.repeatOf(itemId);
      // After it was last done, the API takes its one time apart
      const { at, ...sent } = repeat as { at?: string | null };
      const made = series(itemId, {
        rule: null,
        if_missed: null,
        starts_on: "2026-12-17",
        times: at ? [at] : [],
        ...sent,
      });
      this.repeats.set(itemId, { series: made, occurrences: was.occurrences });
      return { value: this.repeatOf(itemId) };
    }
    if (action === "reminders") {
      const made = reminder(itemId, body.when as Body, ++this.made);
      this.reminders.set(itemId, [...this.remindersOf(itemId), made]);
      return { value: made, summary: made.said };
    }
    return null;
  }

  /** A write of `scope` ("items", "occurrences" or "reminders"), or null when it isn't one of these. */
  write(
    scope: string,
    id: string,
    method: string,
    action: string,
    body: unknown,
  ): TimeWrite | null {
    const sent = (body ?? {}) as Body;
    if (scope === "occurrences") return this.onOccurrence(id, action, sent);
    if (scope === "items") return method === "GET" ? null : this.onItem(id, action, sent);
    if (scope === "reminders" && method === "DELETE") {
      for (const [itemId, list] of this.reminders)
        this.reminders.set(
          itemId,
          list.filter((r) => r.id !== id),
        );
      return { value: null, summary: "Removed the reminder" };
    }
    return null;
  }
}
