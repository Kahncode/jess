// The card under a reply that went over a limit (features §21, D99): Jess still answers what you type, and raising the
// limit is a tap. It goes once you are under again.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Card } from "@/components/surfaces";
import { limitFor, limitsQuery, useSetLimit } from "@/routes/costs/data";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";
import type { Message } from "./data";

type Over = NonNullable<Message["over_limit"]>;

/** The limit it is about, while it is still reached. */
function useReached({ target }: Over) {
  const { data = [] } = useQuery(limitsQuery);
  const limit = limitFor(data, target);
  return limit?.level === "reached" ? limit : undefined;
}

/** The first of the month after this one. */
function nextMonth(now: Date): Date {
  return new Date(now.getFullYear(), now.getMonth() + 1, 1);
}

export function CapCard({ over }: { over: Over }) {
  const format = useFormat();
  const setLimit = useSetLimit();
  const say = useSay();
  const limit = useReached(over);
  const [choosing, setChoosing] = useState(false);
  const [typed, setTyped] = useState("");
  if (!limit) return null;
  const { target } = limit;
  const everything = !target.space_id && !target.project_id && !target.routine;
  // Half more, as the Inbox's card offers
  const more = Math.ceil(Math.max(limit.amount * 1.5, limit.amount + 1));
  const raise = (amount: number) =>
    void setLimit(target, amount).catch(() => {
      say("I couldn't change the limit. Try again.");
    });
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    raise(Number(typed));
  };
  const title = `You're over this month's ${format.dollars(limit.amount)}${everything ? "" : ` for ${limit.name}`}`;
  return (
    <Card label={title}>
      <div>
        <h3>{title}</h3>
        <p className="muted">
          I still answer what you type. What I do by myself has stopped until{" "}
          {format.day(nextMonth(new Date()))}.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          action="confirm"
          onClick={() => {
            raise(more);
          }}
        >
          Raise to {format.dollars(more)}
        </Button>
        <Button
          action="edit"
          aria-expanded={choosing}
          onClick={() => {
            setChoosing(!choosing);
          }}
        >
          Choose another amount
        </Button>
      </div>
      {choosing && (
        <form className="flex flex-wrap items-end gap-2" onSubmit={submit}>
          <Field
            label="A month, in dollars"
            type="number"
            inputMode="decimal"
            min={0}
            max={100_000}
            step="0.01"
            required
            autoFocus
            value={typed}
            onChange={(event) => {
              setTyped(event.target.value);
            }}
          />
          <Button action="confirm" type="submit">
            Set the limit
          </Button>
        </form>
      )}
    </Card>
  );
}
