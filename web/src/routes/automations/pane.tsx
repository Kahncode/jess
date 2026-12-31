// One automation, open in the pane (jess-automations.js): its name, kind and space, its buttons by kind, what opens
// under them, then what it does, what a routine is made of and its last runs beside its facts.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { isEmpty, isShipped, type MadeRoutine, routinesQuery } from "@/routes/routines/data";
import { RoutineParts } from "@/routes/routines/routine";
import { useRoutineWrites } from "@/routes/routines/writes";
import { Said } from "@/routes/settings/parts";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { MoveCard, PauseCard } from "./cards";
import { Facts } from "./facts";
import { type Automation, idOf, isMade, KINDS, troubleOf } from "./data";
import { SortedMail } from "./sorted-mail";
import type { AutomationsState } from "./use-automations";
import { Trouble } from "./trouble";
import { whatHappened, whatItDoes } from "./words";
import type { AutomationWrites } from "./writes";

interface PaneProps {
  automation: Automation;
  state: AutomationsState;
  writes: AutomationWrites;
  /** What it is made of, when it is a routine. */
  routine?: MadeRoutine | undefined;
  /** Whether a part of it is being written, or when it runs isn't saved. */
  writing: boolean;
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

/** A routine you added can go again. Those Jess ships are paused, or have their parts turned off.
 * Not while something typed isn't saved: it would go with it. */
function DeleteRoutine({ routine, state, writes, writing }: PaneProps) {
  if (writing || !routine || isShipped(routine)) return null;
  return (
    <Button
      action="delete"
      variant="delete"
      onClick={() => {
        void writes.removeRoutine(routine.id);
        state.show(null);
      }}
    >
      Delete
    </Button>
  );
}

function RoutineButtons({ automation, state, writes }: Omit<PaneProps, "writing">) {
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

/** Off until it ran once: with every part off there is nothing to try. */
function NotOnYetButtons(props: PaneProps) {
  const { automation, writes, routine } = props;
  return (
    <>
      {!(routine && isEmpty(routine)) && (
        <Button
          action="run"
          variant="primary"
          onClick={() => void writes.runNow(automation.routine ?? "")}
        >
          Try it now
        </Button>
      )}
      <DeleteRoutine {...props} />
    </>
  );
}

/** Its buttons, by kind and group, as the mockup shows them. */
function Buttons(props: PaneProps) {
  const { automation, state, writes, routine } = props;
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
      <>
        <Button action="run" variant="primary" onClick={() => void writes.resume(automation)}>
          Resume
        </Button>
        <DeleteRoutine {...props} />
      </>
    );
  // Held by its space or its task: resumed there
  if (paused) return <OpenTask automation={automation} />;
  if (automation.group === "not_on_yet") return <NotOnYetButtons {...props} />;
  // Nothing to run, skip or move while every part is off
  if (routine && isEmpty(routine) && automation.group !== "running_now")
    return <PauseButton state={state} />;
  // Stopped by its label, its task or its space
  if (automation.follow_id) return <OpenTask automation={automation} />;
  if (automation.kind === "routine")
    return <RoutineButtons automation={automation} state={state} writes={writes} />;
  return <PauseButton state={state} />;
}

function WhatHappened({ automation }: { automation: Automation }) {
  const format = useFormat();
  const lines = whatHappened(format, automation);
  return (
    <section className="sec">
      <h2>What happened</h2>
      {lines.length ? (
        <div className="runs num">
          {lines.map(({ key, when, words, cost }) => (
            <div className="contents" key={key}>
              <span className="muted">{when}</span>
              <span>{words}</span>
              <span className="muted">{cost}</span>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted">
          {automation.group === "not_on_yet"
            ? "Not yet. It stays off until it has run once and you've seen what it does."
            : "Not yet. This is the first time."}
        </p>
      )}
    </section>
  );
}

/** The card a button opened: pausing it, or moving its next run. */
function OpenedCard({
  automation,
  state,
  writes,
}: Pick<PaneProps, "automation" | "state" | "writes">) {
  const close = () => {
    state.setOpening(null);
  };
  if (state.opening === "pausing")
    return <PauseCard automation={automation} writes={writes} onClose={close} />;
  if (state.opening === "moving")
    return <MoveCard automation={automation} writes={writes} onClose={close} />;
  return null;
}

export function AutomationPane({
  automation,
  state,
  writes,
}: Omit<PaneProps, "routine" | "writing">) {
  const [writing, setWriting] = useState(false);
  const format = useFormat();
  const { data: routines } = useQuery({ ...routinesQuery, enabled: isMade(automation) });
  const routine = routines?.find(({ runs_as }) => runs_as === automation.routine);
  const routineWrites = useRoutineWrites();
  const trouble = troubleOf(automation);
  const { data: spaces } = useQuery(spacesQuery);
  const space = automation.space_id
    ? spaces?.find((s) => s.id === automation.space_id)?.name
    : "Every space";
  return (
    <section aria-label={automation.name}>
      <div>
        <h2>{automation.name}</h2>
        <p className="muted">{[KINDS[automation.kind].label, space].filter(Boolean).join(" · ")}</p>
      </div>
      {automation.kind === "routine" && <Trouble automation={automation} />}
      {!trouble && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Buttons {...{ automation, state, writes, routine, writing }} />
          </div>
          <OpenedCard automation={automation} state={state} writes={writes} />
        </>
      )}
      <div className="aside">
        <div className="page">
          {/* While it is broken, what happened is what matters: the rest is under it, and stays open */}
          {trouble && <WhatHappened automation={automation} />}
          {!trouble && <p className="read">{whatItDoes(format, automation)}</p>}
          {automation.routine === "mail.sort" && <SortedMail />}
          {routine && (
            <RoutineParts
              routine={routine}
              writes={routineWrites}
              onWriting={(on) => {
                setWriting(on);
                state.hold(on ? idOf(automation) : null);
              }}
            />
          )}
          {!trouble && <WhatHappened automation={automation} />}
        </div>
        <Facts automation={automation} empty={routine ? isEmpty(routine) : false} />
      </div>
    </section>
  );
}
