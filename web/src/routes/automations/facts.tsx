// The facts of one automation, beside it in the pane: when, what it uses, its cost and the most it may cost.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

import { limitOn, limitsQuery } from "@/routes/costs/data";
import { LimitField } from "@/routes/costs/limit-field";
import { pageOf, titleOf } from "@/routes/library/data";
import { useFormat } from "@/shell/format";
import type { Automation } from "./data";
import { whenWords } from "./words";

/** The most it may cost a month: optional. */
function RoutineLimit({ routine, name }: { routine: string; name: string }) {
  const { data: limits } = useQuery(limitsQuery);
  if (!limits) return null;
  return (
    <div className="contents">
      <dt className="small">Most a month, in dollars</dt>
      <dd>
        <LimitField target={{ routine }} name={name} amount={limitOn(limits, { routine })} />
      </dd>
    </div>
  );
}

/** The scripts and skills it stands on, each by its page in the Brain. */
function Uses({ uses }: Pick<Automation, "uses">) {
  if (!uses.length) return "Built in";
  return (
    <span className="flex flex-wrap gap-x-3">
      {uses.map(({ kind, name }) => (
        <Link
          key={pageOf(kind, name)}
          className="link"
          to="/brain"
          search={{ open: pageOf(kind, name) }}
        >
          {titleOf(name)}
        </Link>
      ))}
    </span>
  );
}

export function Facts({ automation, empty }: { automation: Automation; empty: boolean }) {
  const format = useFormat();
  const facts: [string, ReactNode][] = [
    ["When", empty ? "Not while every part is off" : whenWords(format, automation)],
    ["Uses", <Uses key="uses" uses={automation.uses} />],
  ];
  // A reminder you set always comes; what the others may do alone is in Settings once that page exists
  if (automation.kind === "reminder") facts.push(["May do alone", "Always on"]);
  facts.push(["Cost", `${format.dollars(automation.cost)} this month`]);
  return (
    <dl className="facts one">
      {facts.map(([term, value]) => (
        <div className="contents" key={term}>
          <dt className="small">{term}</dt>
          <dd>{value}</dd>
        </div>
      ))}
      {automation.routine && <RoutineLimit routine={automation.routine} name={automation.name} />}
    </dl>
  );
}
