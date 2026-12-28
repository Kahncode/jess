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
import { useStep, useStepSubmit } from "@/routes/setup/step";
import { useFormat } from "@/shell/format";
import { useWrite } from "@/shell/undo-context";

const TITLES: Record<number, string> = {
  1: "A moment together",
  2: "Two moments together",
  3: "Three moments together",
};

function Moments({ rituals }: { rituals: readonly Ritual[] }) {
  const format = useFormat();
  const writes = useRitualWrites();
  const { resume, pause, runNow } = useAutomationWrites();
  const { data: automations } = useQuery(automationsQuery);
  const [setting, setSetting] = useState<string | null>(null);
  const open = rituals.find(({ id }) => id === setting);
  const turn = (ritual: Ritual, on: boolean) => {
    const automation = automations?.find(({ routine }) => routine === ritual.routine);
    if (!automation) return;
    if (!on) void pause(automation, null);
    // One that never ran goes on once it did
    else if (ritual.is_on) void resume(automation);
    else void runNow(ritual.routine);
  };
  const isOn = ({ routine, is_on }: Ritual) =>
    is_on && automations?.find((each) => each.routine === routine)?.paused?.by !== "itself";
  return (
    <>
      <Card>
        <Lines>
          {rituals.map((ritual) => {
            const when = shortWhen(format, ritual) || "No time yet";
            return (
              <Line
                key={ritual.id}
                main={ritual.name}
                note={ritual.parts
                  .filter((part) => part.is_on)
                  .map(({ name }) => name)
                  .join(", ")}
                end={
                  <>
                    <Button
                      small
                      aria-expanded={setting === ritual.id}
                      aria-label={`${ritual.name}: ${when}`}
                      onClick={() => {
                        setSetting(setting === ritual.id ? null : ritual.id);
                      }}
                    >
                      <span className="num">{when}</span>
                    </Button>
                    <Switch
                      label={ritual.name}
                      on={isOn(ritual)}
                      onChange={(on) => {
                        turn(ritual, on);
                      }}
                    />
                  </>
                }
              />
            );
          })}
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
  const { step } = useStep();
  const { data = [] } = useQuery(ritualsQuery);
  const rituals = data.filter(isShipped);
  const { submit, busy, refused } = useStepSubmit(
    async () => {
      const body = { key: step.id };
      const { value } = await write((init) =>
        api.POST("/api/onboarding/confirm", { body, ...init }),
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
      <Moments rituals={rituals} />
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
