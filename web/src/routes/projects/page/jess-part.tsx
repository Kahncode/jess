// Jess on this task, project or goal (plan-item-2-page.js): what Jess is at now or what holds it, what it does next,
// each with Skip, and who has it: pause Jess here, take the task over, or give it to Jess. What it made is its own part.

import { Link } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";

import type { Schemas } from "@/api/client";
import type { Action } from "@/components/actions";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Markdown } from "@/components/markdown";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { written } from "@/lib/markers";
import { useAssistant } from "@/lib/theme";
import { timeOrWhen } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import { OPEN } from "../statuses";
import { named } from "../words";
import { type Changes, useItemWrites } from "../writes";
import { type Step, useJessSteps } from "./jess-steps";
import { KIND_WORD } from "./more";

type Held = NonNullable<Schemas["JessAtWork"]["held_by"]>;

const HELD: Record<Held, string> = {
  // Of what it is in: a pause of its own has its panel
  paused: "I'm paused on what this is in. I start once you resume me there.",
  space_paused: "Its space is paused. I start once it is resumed.",
  not_kept: "I start once you keep what it is in.",
  set_aside: "It is set aside. I start once you bring it back.",
  waiting: "I go on once its wait is over.",
  blocked: "I start once what comes before it is done.",
  steps: "I finish it once what is under it is done.",
  agent: "I leave it to the agent that is on it.",
  limit: "I reached a spending limit. I go on once it allows.",
};

/** Blocked, by what: itself, or what it is in. */
function heldWords(item: Detail, by: Held): string {
  const blockers = item.links
    .filter((each) => each.kind === "blocks" && each.direction === "from")
    .map((each) => each.item)
    .filter(({ status }) => OPEN.includes(status));
  const all = [...blockers, ...item.waits_above.map(({ blocker }) => blocker)];
  const titles = [...new Set(all.map(({ title }) => `"${title}"`))];
  if (by !== "blocked" || !titles.length) return HELD[by];
  return `I start once ${named(titles)} ${titles.length > 1 ? "are" : "is"} done.`;
}

/** What Jess is at on it now, or what it waits for. */
function Now({ item, work }: { item: Detail; work: Schemas["JessAtWork"] }) {
  const format = useFormat();
  if (work.state === "working")
    return <Working words={work.doing ?? `On it since ${timeOrWhen(format, work.since)}`} />;
  if (work.state === "waiting")
    return (
      <p role="status">
        I need your answer. It&apos;s in the{" "}
        <Link className="link" to="/inbox">
          Inbox
        </Link>
        .
      </p>
    );
  return (
    <p role="status">
      {work.held_by ? heldWords(item, work.held_by) : "I start on it in a minute."}
    </p>
  );
}

function Steps({ steps, run }: { steps: Step[]; run: (write: () => Promise<unknown>) => void }) {
  return (
    <div>
      {steps.map(({ key, when, what, skip }) => (
        <div key={key} className="p-next">
          <span>
            <span className="small muted num">{when}</span>
            <br />
            {what}
          </span>
          {skip && (
            <Button
              small
              aria-label={`Skip: ${what}, ${when}`}
              onClick={() => {
                run(skip);
              }}
            >
              Skip
            </Button>
          )}
        </div>
      ))}
    </div>
  );
}

const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

function Paused({ since, steps }: { since: string; steps: Step[] }) {
  const format = useFormat();
  return (
    <div className="p-paused">
      <b className="flex items-center gap-2">
        <Icon name="pause" />
        Paused since {timeOrWhen(format, since)}
      </b>
      <p>I don&apos;t work, chase or remind here. Its time in your week stays.</p>
      {steps.length > 0 && (
        <p className="small muted">On hold: {steps.map(({ what }) => lower(what)).join("; ")}.</p>
      )}
    </div>
  );
}

interface Control {
  label: string;
  action: Action;
  change: Changes;
  said: string;
}

/** Who has it, and whether Jess may do anything on it. */
function controlsOf(item: Detail, idle: boolean, name: string): Control[] {
  const word = KIND_WORD[item.preset];
  if (item.jess_paused)
    return [
      {
        label: `Resume ${name} here`,
        action: "run",
        change: { jess_paused: false },
        said: `I'm back on this ${word}`,
      },
    ];
  const pause: Control = {
    label: `Pause ${name} here`,
    action: "pause",
    change: { jess_paused: true },
    said: `I'm paused on this ${word}`,
  };
  const take: Control = {
    label: "I'll do it",
    action: "self",
    change: { owner: "you" },
    said: "It's yours now",
  };
  const give: Control = {
    label: `Give it to ${name}`,
    action: "forward",
    change: { owner: "jess" },
    said: "I'm on it",
  };
  const task = item.preset === "task";
  return [
    ...(idle && task ? [] : [pause]),
    ...(task && item.owner === "jess" ? [take] : []),
    // One that never ends is never done: there is nothing to give
    ...(task && item.owner !== "jess" && item.done_kind === "finite" ? [give] : []),
  ];
}

export function JessPart({ item }: { item: Detail }) {
  const writes = useItemWrites();
  const steps = useJessSteps(item);
  const [failed, setFailed] = useState(false);
  const { name } = useAssistant();
  if (!OPEN.includes(item.status)) return null;
  const run = (write: () => Promise<unknown>) => {
    setFailed(false);
    write().catch(() => {
      setFailed(true);
    });
  };
  const { jess_at_work: work, jess_paused_since: since } = item;
  const idle = !work && !steps.length;
  const title = `${name} on this ${KIND_WORD[item.preset]}`;
  let body: ReactNode = (
    <>
      {work && <Now item={item} work={work} />}
      {steps.length > 0 && <Steps steps={steps} run={run} />}
      {idle && <p className="muted">Nothing planned here.</p>}
    </>
  );
  if (since) body = <Paused since={since} steps={steps} />;
  return (
    <section className="p-section" aria-label={title}>
      <h2>{title}</h2>
      {failed && <Warning>That didn&apos;t go through. Try again.</Warning>}
      {body}
      <div className="flex flex-wrap gap-2">
        {controlsOf(item, idle, name).map(({ label, action, change, said }) => (
          <Button
            key={label}
            action={action}
            onClick={() => {
              run(() => writes.change(item.id, change, () => said));
            }}
          >
            {label}
          </Button>
        ))}
      </div>
    </section>
  );
}

/** What its last work on it came to, or has so far. */
export function MadePart({ item: { jess_made: made } }: { item: Detail }) {
  const format = useFormat();
  if (!made) return null;
  return (
    <section className="p-section" aria-label="What I made">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="grow">What I made</h2>
        <span className="small muted num">{timeOrWhen(format, made.at)}</span>
      </div>
      <Markdown text={written(format, made.text)} />
    </section>
  );
}
