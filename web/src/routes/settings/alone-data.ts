// What Jess can do alone (tech §1.5): the actions of each connection and what you allowed, by space. An action you
// didn't allow asks.

import { useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

/** The page's id in Settings, for what links to it. */
export const ALONE = "what-i-can-do-alone";

/** An entry of the list: a connection's actions, or the work Jess takes, which goes through none. */
export interface Entry extends Pick<Schemas["ConnectionActions"], "connection" | "actions"> {
  key: string;
  title: string;
  /** Where its actions come from. */
  note?: string;
  /** Each kind of work is for one space, and is always told. */
  work?: true;
}
export type Action = Schemas["ActionView"];
export type Rule = Schemas["TrustRuleView"];
export type Level = Rule["level"];

const isWork = ({ action }: Action) => action.startsWith("work.");

/** What goes through no connection is what Jess keeps itself: your plan and tasks, then the kinds of work it takes. */
export function entriesOf(connections: readonly Schemas["ConnectionActions"][]): Entry[] {
  const entries = connections.flatMap(({ connection, name, actions }): Entry[] => {
    if (connection !== "jess") return [{ key: connection, connection, title: name, actions }];
    return [
      {
        key: connection,
        connection,
        title: "Your plan and tasks",
        actions: actions.filter((action) => !isWork(action)),
      },
      {
        key: "work",
        connection,
        title: "Work I take",
        note: "Learned from your answers. A new kind of work asks first. Whatever I send, buy or sign asks too.",
        work: true,
        actions: actions.filter(isWork),
      },
    ];
  });
  return entries.filter(({ actions }) => actions.length);
}

export const trustQuery = liveQuery({
  queryKey: ["trust"],
  queryFn: async () => dataOf(await api.GET("/api/trust")),
  tables: ["trust_rules", "connections", "spaces", "work_kinds"],
});

/** What you allowed for the action: a rule that has it ask is not one. */
export const allowedOf = (action: Action) => action.rules.filter(({ level }) => level !== "ask");

/** Whether it still asks in the space: allowed for one person only, it asks for the others. */
export const asksIn = (action: Action, spaceId: string) =>
  !allowedOf(action).some((rule) => rule.space_id === spaceId && rule.recipient === null);

/** Rules for one recipient that ask: tighter than what everyone else gets. */
export const askedFor = (action: Action) =>
  action.rules.filter(({ level, recipient }) => level === "ask" && recipient !== null);

/** The entry open: by its key, or by a rule of its own, as Activity links to one. */
const entryOf = (entries: readonly Entry[], open?: string) =>
  entries.find(
    ({ key, actions }) =>
      key === open || actions.some(({ rules }) => rules.some(({ id }) => id === open)),
  );

/** The entry open, kept once its rule is gone: taking the rule back leaves you where you were. */
export function useOpened(entries: readonly Entry[], open?: string) {
  const [last, setLast] = useState<{ open?: string | undefined; key?: string }>({});
  const found = entryOf(entries, open);
  if (found && (last.open !== open || last.key !== found.key)) setLast({ open, key: found.key });
  return found ?? (last.open === open ? entryOf(entries, last.key) : undefined);
}

/** "2 of 7 without asking". */
export function countOf({ actions }: Entry): string {
  const alone = actions.filter((action) => allowedOf(action).length).length;
  if (alone) return `${String(alone)} of ${String(actions.length)} without asking`;
  return actions.length === 1 ? "It asks" : `All ${String(actions.length)} ask`;
}

const REFUSED = {
  above_ceiling: "I can't do this one with less asking.",
  updating: "I'm updating, back shortly. Nothing changed.",
};

/** Allows an action, changes how, or takes it back; `refused` says why the last one didn't go through. */
export function useAllow() {
  const write = useWrite();
  const [refused, setRefused] = useState("");
  const tell = (sending: Promise<unknown>) => {
    setRefused("");
    sending.catch((error: unknown) => {
      setRefused(refusalText(error, REFUSED));
    });
  };
  return {
    refused,
    allow: (body: Schemas["SetTrustRule"]) => {
      tell(write((init) => api.PUT("/api/trust/rules", { body, ...init })));
    },
    takeBack: (rule: Rule) => {
      const params = { path: { rule_id: rule.id } };
      tell(write((init) => api.DELETE("/api/trust/rules/{rule_id}", { params, ...init })));
    },
  };
}
