// Onboarding, the moments you have together (setup-onboarding-2.js): each ritual Jess ships, with its time and a switch.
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
import { isShipped, type Ritual, ritualsQuery } from "@/routes/rituals/data";
import { shortWhen } from "@/routes/rituals/schedule";
import { WhenCard } from "@/routes/rituals/when";
import { useRitualWrites } from "@/routes/rituals/writes";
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

/** Whether a ritual is on, and turning it on or off, as Automations does. One never on yet waits for Keep these. */
function useTurning() {
  const { resume, pause } = useAutomationWrites();
  const { data: progress } = useQuery(onboardingQuery);
  const [chosen, setChosen] = useState<Readonly<Record<string, boolean>>>({});
  // Kept before, one that is still off is one you turned off
  const fromStart = progress?.marks.routines !== "confirmed";
  const { data: automations } = useQuery(automationsQuery);
  const automationOf = ({ routine }: Ritual) =>
    automations?.find((each) => each.routine === routine);
  const turn = (ritual: Ritual, on: boolean) => {
    if (!ritual.is_on) {
      setChosen({ ...chosen, [ritual.id]: on });
      return;
    }
    const automation = automationOf(ritual);
    if (!automation) return;
    if (on) void resume(automation);
    else void pause(automation, null);
  };
  const isOn = (ritual: Ritual) =>
    ritual.is_on ? automationOf(ritual)?.paused?.by !== "itself" : (chosen[ritual.id] ?? fromStart);
  return { isOn, turn };
}

interface MomentProps {
  ritual: Ritual;
  on: boolean;
  onTurn: (on: boolean) => void;
  /** Its time is being set, under the list. */
  setting: boolean;
  onSet: () => void;
}

function Moment({ ritual, on, onTurn, setting, onSet }: MomentProps) {
  const when = shortWhen(useFormat(), ritual) || "No time yet";
  return (
    <Line
      main={ritual.name}
      note={ritual.parts
        .filter((part) => part.is_on)
        .map(({ name }) => name)
        .join(", ")}
      end={
        <>
          <Button
            small
            aria-expanded={setting}
            aria-label={`${ritual.name}: ${when}`}
            onClick={onSet}
          >
            <span className="num">{when}</span>
          </Button>
          <Switch label={ritual.name} on={on} onChange={onTurn} />
        </>
      }
    />
  );
}

interface MomentsProps extends ReturnType<typeof useTurning> {
  rituals: readonly Ritual[];
}

function Moments({ rituals, isOn, turn }: MomentsProps) {
  const writes = useRitualWrites();
  const [setting, setSetting] = useState<string | null>(null);
  const open = rituals.find(({ id }) => id === setting);
  return (
    <>
      <Card>
        <Lines>
          {rituals.map((ritual) => (
            <Moment
              key={ritual.id}
              ritual={ritual}
              on={isOn(ritual)}
              onTurn={(on) => {
                turn(ritual, on);
              }}
              setting={setting === ritual.id}
              onSet={() => {
                setSetting(setting === ritual.id ? null : ritual.id);
              }}
            />
          ))}
        </Lines>
      </Card>
      {open && (
        <WhenCard
          key={open.id}
          ritual={open}
          writes={writes}
          title={`When: ${open.name}`}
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
  const { data = [] } = useQuery(ritualsQuery);
  const rituals = data.filter(isShipped);
  const { submit, busy, refused } = useStepSubmit(
    async () => {
      const off = rituals.filter((each) => each.shipped && !each.is_on && !turning.isOn(each));
      const body = { off: off.map(({ id }) => id) };
      const { value } = await write((init) =>
        api.POST("/api/rituals/keep-shipped", { body, ...init }),
      );
      queryClient.setQueryData(onboardingQuery.queryKey, value);
    },
    (error) => refusalText(error, {}),
  );
  return (
    <>
      <Say title={TITLES[rituals.length] ?? "Our moments together"}>
        Between them I stay quiet unless something can&apos;t wait.
      </Say>
      {/* Beside the step's form, not in it: setting a time has a form of its own */}
      <Moments rituals={rituals} {...turning} />
      <p className="small muted">
        The times follow your hours. Later you can change what is in each, and add your own.
      </p>
      <ReachYou moments={rituals.length} />
      <form className="contents" onSubmit={submit}>
        {refused && <Warning>{refused}</Warning>}
        <StepEnd go="Keep these" action="confirm" busy={busy} />
      </form>
    </>
  );
}
