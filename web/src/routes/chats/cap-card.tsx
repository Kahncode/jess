// The card under a reply that went over a limit (features §21, D99): Jess still answers what you type, and raising the
// limit is a tap. It goes once you are under again.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Card } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { useSay, useWrite } from "@/shell/undo-context";
import { limitsQuery, type Message } from "./data";

type Over = NonNullable<Message["over_limit"]>;

/** The limit it is about, while it is still reached. */
function useReached({ target }: Over) {
  const { data = [] } = useQuery(limitsQuery);
  const same = (one: string | null | undefined, other: string | null | undefined) =>
    (one ?? null) === (other ?? null);
  return data.find(
    (limit) =>
      limit.level === "reached" &&
      same(limit.target.space_id, target.space_id) &&
      same(limit.target.project_id, target.project_id) &&
      same(limit.target.routine, target.routine),
  );
}

/** The first of the month after this one. */
function nextMonth(now: Date): Date {
  return new Date(now.getFullYear(), now.getMonth() + 1, 1);
}

export function CapCard({ over }: { over: Over }) {
  const format = useFormat();
  const write = useWrite();
  const say = useSay();
  const limit = useReached(over);
  const [choosing, setChoosing] = useState(false);
  const [typed, setTyped] = useState("");
  if (!limit) return null;
  const { target } = limit;
  const everything = !target.space_id && !target.project_id && !target.routine;
  const dollars = (amount: number) => format.amount(amount, "USD");
  // Half more, as the Inbox's card offers
  const more = Math.ceil(Math.max(limit.amount * 1.5, limit.amount + 1));
  const raise = (amount: number) =>
    void write((init) => api.PUT("/api/costs/limits", { body: { target, amount }, ...init })).catch(
      () => {
        say("I couldn't change the limit. Try again.");
      },
    );
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    raise(Number(typed));
  };
  const title = `You're over this month's ${dollars(limit.amount)}${everything ? "" : ` for ${limit.name}`}`;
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
          Raise to {dollars(more)}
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
