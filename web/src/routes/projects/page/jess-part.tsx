// Jess on this task (plan-item-2-page.js): what Jess does here next. So far, its reminders, each with when it comes;
// one that comes once can be skipped.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { useAssistant } from "@/lib/theme";
import type { Detail } from "../data";
import { type Reminder, remindersQuery, useTimeWrites } from "../time-writes";
import { KIND_WORD } from "./more";

/** "Remind you", or for one that says more than its time, "Remind you when Book the room is done, …". */
function whatOf(reminder: Reminder): string {
  if (reminder.kind === "at") return "Remind you";
  return reminder.said.replace(/^I'll remind you/, "Remind you").replace(/\.$/, "");
}

export function JessPart({ item }: { item: Detail }) {
  const format = useFormat();
  const writes = useTimeWrites();
  const { data: reminders = [] } = useQuery(remindersQuery(item.id));
  const [failed, setFailed] = useState(false);
  const { name } = useAssistant();
  const coming = reminders.filter((r) => r.next_at !== null);
  if (!coming.length) return null;
  const title = `${name} on this ${KIND_WORD[item.preset]}`;
  return (
    <section className="p-section" aria-label={title}>
      <h2>{title}</h2>
      {failed && <Warning>That didn&apos;t go through. Try again.</Warning>}
      <div>
        {coming.map((reminder) => {
          const when = reminder.next_at ? format.when(reminder.next_at) : "";
          return (
            <div key={reminder.id} className="p-next">
              <span>
                <span className="small muted num">{when}</span>
                <br />
                {whatOf(reminder)}
              </span>
              {reminder.kind !== "before_due" && (
                <Button
                  small
                  aria-label={`Skip: ${when}`}
                  onClick={() => {
                    setFailed(false);
                    writes.unremind(reminder.id).catch(() => {
                      setFailed(true);
                    });
                  }}
                >
                  Skip
                </Button>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
