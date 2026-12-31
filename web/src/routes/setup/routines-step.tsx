// Onboarding, the moments you have together (setup-onboarding-2.js): each routine Jess ships, with its time and a switch.
// The API says which there are. The time opens what sets it; the button says that these fit, changed or not. Under them,
// the notifications of this device.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Card, Line, Lines, Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { automationsQuery } from "@/routes/automations/data";
import { useAutomationWrites } from "@/routes/automations/writes";
import { isShipped, type MadeRoutine, routinesQuery } from "@/routes/routines/data";
import { shortWhen } from "@/routes/routines/schedule";
import { useStart } from "@/routes/routines/use-start";
import { WhenCard } from "@/routes/routines/when";
import { useRoutineWrites } from "@/routes/routines/writes";
import { refusalText } from "@/routes/settings/data";
import { Say, StepEnd } from "@/routes/setup/frame";
import { onboardingQuery } from "@/routes/setup/progress";
import { ReachYou } from "@/routes/setup/reach-you";
import { useStepSubmit } from "@/routes/setup/step";
import { useFormat } from "@/shell/format";
import { useWrite } from "@/shell/undo-context";

const TITLES: Record<number, string> = {
  1: "A moment together",
  2: "Two moments together",
  3: "Three moments together",
};

/** Whether a routine is on, and turning it on or off, as Automations does. One never on yet waits for Keep these. */
function useTurning() {
  const { resume, pause } = useAutomationWrites();
  const { data: progress } = useQuery(onboardingQuery);
  const [chosen, setChosen] = useState<Readonly<Record<string, boolean>>>({});
  // Kept before, one that is still off is one you turned off
  const fromStart = progress?.marks.routines !== "confirmed";
  const { data: automations } = useQuery(automationsQuery);
  const automationOf = ({ runs_as }: MadeRoutine) =>
    automations?.find((each) => each.routine === runs_as);
  const turn = (routine: MadeRoutine, on: boolean) => {
    if (!routine.is_on) {
      setChosen({ ...chosen, [routine.id]: on });
      return;
    }
    const automation = automationOf(routine);
    if (!automation) return;
    if (on) void resume(automation);
    else void pause(automation, null);
  };
  const isOn = (routine: MadeRoutine) =>
    routine.is_on
      ? automationOf(routine)?.paused?.by !== "itself"
      : (chosen[routine.id] ?? fromStart);
  return { isOn, turn };
}

interface MomentProps {
  routine: MadeRoutine;
  on: boolean;
  onTurn: (on: boolean) => void;
  /** Its time is being set, under the list. */
  setting: boolean;
  onSet: () => void;
}

function Moment({ routine, on, onTurn, setting, onSet }: MomentProps) {
  const when = shortWhen(useFormat(), routine) || "No time yet";
  return (
    <Line
      main={routine.name}
      note={routine.parts
        .filter((part) => part.is_on)
        .map(({ name }) => name)
        .join(", ")}
      end={
        <>
          <Button
            small
            aria-expanded={setting}
            aria-label={`${routine.name}: ${when}`}
            onClick={onSet}
          >
            <span className="num">{when}</span>
          </Button>
          <Switch label={routine.name} on={on} onChange={onTurn} />
        </>
      }
    />
  );
}

/** What sets its time. */
function SetWhen(props: Parameters<typeof useStart>[0]) {
  const { routine } = props;
  return <WhenCard routine={routine} start={useStart(props)} title={`When: ${routine.name}`} />;
}

interface MomentsProps extends ReturnType<typeof useTurning> {
  routines: readonly MadeRoutine[];
}

function Moments({ routines, isOn, turn }: MomentsProps) {
  const writes = useRoutineWrites();
  const [setting, setSetting] = useState<string | null>(null);
  const open = routines.find(({ id }) => id === setting);
  return (
    <>
      <Card>
        <Lines>
          {routines.map((routine) => (
            <Moment
              key={routine.id}
              routine={routine}
              on={isOn(routine)}
              onTurn={(on) => {
                turn(routine, on);
              }}
              setting={setting === routine.id}
              onSet={() => {
                setSetting(setting === routine.id ? null : routine.id);
              }}
            />
          ))}
        </Lines>
      </Card>
      {open && (
        <SetWhen
          key={open.id}
          routine={open}
          writes={writes}
          onSaved={() => {
            setSetting(null);
          }}
        />
      )}
    </>
  );
}

export function RoutinesStep() {
  const write = useWrite();
  const queryClient = useQueryClient();
  const turning = useTurning();
  const { data = [] } = useQuery(routinesQuery);
  const routines = data.filter(isShipped);
  const { submit, busy, refused } = useStepSubmit(
    async () => {
      const off = routines.filter((each) => each.shipped && !each.is_on && !turning.isOn(each));
      const body = { off: off.map(({ id }) => id) };
      const { value } = await write((init) =>
        api.POST("/api/routines/keep-shipped", { body, ...init }),
      );
      queryClient.setQueryData(onboardingQuery.queryKey, value);
    },
    (error) => refusalText(error, {}),
  );
  return (
    <>
      <Say title={TITLES[routines.length] ?? "Our moments together"}>
        Between them I stay quiet unless something can&apos;t wait.
      </Say>
      {/* Beside the step's form, not in it: setting a time has a form of its own */}
      <Moments routines={routines} {...turning} />
      <p className="small muted">
        The times follow your hours. Later you can change what is in each, and add your own.
      </p>
      <ReachYou moments={routines.length} />
      <form className="contents" onSubmit={submit}>
        {refused && <Warning>{refused}</Warning>}
        <StepEnd go="Keep these" action="confirm" busy={busy} />
      </form>
    </>
  );
}
