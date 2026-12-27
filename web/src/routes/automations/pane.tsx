// One automation, open in the pane (jess-automations.js): its name, kind and space, its buttons by kind, what opens
// under them, then what it does and its last runs beside its facts. The links of Uses to skills and scripts come with
// M12.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { limitOn, limitsQuery } from "@/routes/costs/data";
import { LimitField } from "@/routes/costs/limit-field";
import { Said } from "@/routes/settings/parts";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { MoveCard, PauseCard } from "./cards";
import { type Automation, KINDS } from "./data";
import { SortedMail } from "./sorted-mail";
import type { AutomationsState } from "./use-automations";
import { runWhen, runWords, whatItDoes, whenWords } from "./words";
import type { AutomationWrites } from "./writes";

interface PaneProps {
  automation: Automation;
  state: AutomationsState;
  writes: AutomationWrites;
}

function OpenTask({ automation }: { automation: Automation }) {
  const navigate = useNavigate();
  if (!automation.item_id) return null;
  const itemId = automation.item_id;
  return (
    <Button
      action="show"
      onClick={() => void navigate({ to: "/projects/$itemId", params: { itemId } })}
    >
      Open the task
    </Button>
  );
}

function PauseButton({ state }: { state: AutomationsState }) {
  return (
    <Button
      action="pause"
      aria-expanded={state.opening === "pausing"}
      onClick={() => {
        state.setOpening("pausing");
      }}
    >
      Pause
    </Button>
  );
}

/** What it needs is an account that can't be read: signing in again is its next step. */
function ReconnectAccount({ account }: { account: NonNullable<Automation["account"]> }) {
  const { busy, said, reconnect } = useReconnect({
    connection: account.id,
    problem: account.problem,
  });
  return (
    <>
      <Button action="connect" variant="primary" disabled={busy} onClick={() => void reconnect()}>
        Reconnect {account.name.split(",")[0]}
      </Button>
      {said && <Said text={said} />}
    </>
  );
}

function RoutineButtons({ automation, state, writes }: PaneProps) {
  const name = automation.routine ?? "";
  const running = automation.runs.find(({ status }) => status === "running");
  if (automation.group === "running_now")
    return (
      <>
        {running && (
          <Button action="close" onClick={() => void writes.stop(running.id)}>
            Stop this
          </Button>
        )}
        <PauseButton state={state} />
      </>
    );
  if (automation.account)
    return (
      <>
        <ReconnectAccount account={automation.account} />
        <PauseButton state={state} />
      </>
    );
  const timed = Boolean(automation.next_at) && automation.group !== "failed";
  return (
    <>
      <Button action="run" onClick={() => void writes.runNow(name)}>
        Run now
      </Button>
      {timed && (
        <>
          <Button action="skip" onClick={() => void writes.skipNext(name)}>
            Skip next
          </Button>
          <Button
            action="plan"
            aria-expanded={state.opening === "moving"}
            onClick={() => {
              state.setOpening("moving");
            }}
          >
            Move the next one
          </Button>
        </>
      )}
      <PauseButton state={state} />
    </>
  );
}

/** Its buttons, by kind and group, as the mockup shows them. */
function Buttons({ automation, state, writes }: PaneProps) {
  const { paused } = automation;
  if (automation.kind === "reminder")
    return (
      <>
        <OpenTask automation={automation} />
        {automation.reminder_id && (
          <Button
            action="delete"
            variant="delete"
            onClick={() => void writes.removeReminder(automation.reminder_id ?? "")}
          >
            Remove the reminder
          </Button>
        )}
      </>
    );
  if (paused?.by === "itself")
    return (
      <Button action="run" variant="primary" onClick={() => void writes.resume(automation)}>
        Resume
      </Button>
    );
  // Held by its space or its task: resumed there
  if (paused) return <OpenTask automation={automation} />;
  if (automation.group === "not_on_yet")
    return (
      <Button
        action="run"
        variant="primary"
        onClick={() => void writes.runNow(automation.routine ?? "")}
      >
        Try it now
      </Button>
    );
  // Stopped by its label, its task or its space
  if (automation.follow_id) return <OpenTask automation={automation} />;
  if (automation.kind === "routine")
    return <RoutineButtons automation={automation} state={state} writes={writes} />;
  return <PauseButton state={state} />;
}

function Runs({ automation }: { automation: Automation }) {
  const format = useFormat();
  if (!automation.runs.length)
    return (
      <p className="muted">
        {automation.group === "not_on_yet"
          ? "Not yet. It stays off until it has run once and you've seen what it does."
          : "Not yet. This is the first time."}
      </p>
    );
  return (
    <div className="runs num">
      {automation.runs.map((run) => (
        <div className="contents" key={run.id}>
          <span className="muted">{runWhen(format, run)}</span>
          <span>{runWords(run)}</span>
          <span className="muted">{run.status === "missed" ? "" : format.dollars(run.cost)}</span>
        </div>
      ))}
    </div>
  );
}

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

function Facts({ automation }: { automation: Automation }) {
  const format = useFormat();
  const facts: [string, string][] = [
    ["When", whenWords(format, automation)],
    ["Uses", "Built in"],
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

export function AutomationPane({ automation, state, writes }: PaneProps) {
  const format = useFormat();
  const { data: spaces } = useQuery(spacesQuery);
  const space = automation.space_id
    ? spaces?.find((s) => s.id === automation.space_id)?.name
    : "Every space";
  const close = () => {
    state.setOpening(null);
  };
  return (
    <section aria-label={automation.name}>
      <div>
        <h2>{automation.name}</h2>
        <p className="muted">{[KINDS[automation.kind].label, space].filter(Boolean).join(" · ")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Buttons automation={automation} state={state} writes={writes} />
      </div>
      {state.opening === "pausing" && (
        <PauseCard automation={automation} writes={writes} onClose={close} />
      )}
      {state.opening === "moving" && (
        <MoveCard automation={automation} writes={writes} onClose={close} />
      )}
      <div className="aside">
        <div className="page">
          <p className="read">{whatItDoes(format, automation)}</p>
          {automation.routine === "mail.sort" && <SortedMail />}
          <section className="sec">
            <h2>What happened</h2>
            <Runs automation={automation} />
          </section>
        </div>
        <Facts automation={automation} />
      </div>
    </section>
  );
}
