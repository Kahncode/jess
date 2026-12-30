// The onboarding wizard (features §4b, setup-onboarding-1.js and -2.js): one step at a time, in the order of
// SETUP_STEPS, with its place in the count, Back and Skip. Its place is kept by Jess, not the device: `/setup` opens the
// first step neither done nor skipped, on any device. After the last step, the first time, the onboarding is finished
// and the app opens. With `then`, one step alone (Set up, in Settings or on a card), then back there.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { api } from "@/api/client";
import { Warning } from "@/components/surfaces";
import { returnTo } from "@/lib/return-to";
import { refusalText } from "@/routes/settings/data";
import {
  placeOf,
  setupKeys,
  stepAddress,
  stepsForAll,
  useSetupSteps,
  useStepsDone,
} from "@/routes/setup/data";
import { SetupFrame } from "@/routes/setup/frame";
import { onboardingQuery } from "@/routes/setup/progress";
import { type SetupStep, StepContext } from "@/routes/setup/step";
import { NAVIGATION } from "@/screens";
import { useWrite } from "@/shell/undo-context";

/** `/setup`: where you stopped. */
export function SetupPlace() {
  const steps = useSetupSteps();
  const done = useStepsDone(steps ?? []);
  const progress = useQuery(onboardingQuery);
  if (progress.isError) return <Navigate to={NAVIGATION.home} replace />;
  const place = steps && placeOf(steps, done, progress.data);
  return place && <Navigate to="/setup/$step" params={{ step: place.id }} replace />;
}

/** The way out of the wizard, at any step: the wordmark. */
function Leave() {
  const router = useRouter();
  const home = NAVIGATION.home;
  return (
    <a
      className="wordmark"
      href={home}
      aria-label="jess: leave the setup for now"
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
        event.preventDefault();
        void router.navigate({ href: home });
      }}
    >
      jess
    </a>
  );
}

/** `/setup/<step>`: that step, in the wizard. */
export function WizardStep({ id, then }: { id: string; then?: string | undefined }) {
  const steps = useSetupSteps();
  if (!steps) return null;
  const at = steps.findIndex((step) => step.id === id);
  const step = steps[at];
  if (!step || step.open) return <Navigate to="/setup" replace />;
  // Its own instance for each step: each reads what its own `done` asks
  return <StepView key={step.id} step={step} steps={steps} at={at} then={then} />;
}

function useMoves(steps: SetupStep[], at: number, then: string | undefined) {
  const router = useRouter();
  const write = useWrite();
  const queryClient = useQueryClient();
  const [refused, setRefused] = useState("");
  const go = (href: string) => void router.navigate({ href });
  const fail = (error: unknown) => {
    setRefused(refusalText(error, {}));
  };
  const finish = async () => {
    const body = { keys: setupKeys(steps) };
    const written = await write((init) => api.POST("/api/onboarding/finish", { body, ...init }));
    queryClient.setQueryData(onboardingQuery.queryKey, written.value);
    go(NAVIGATION.home);
  };
  const following = steps[at + 1];
  const previous = steps[at - 1];
  const next = () => {
    setRefused("");
    if (then) go(returnTo(then));
    else if (following) go(stepAddress(following.id));
    else finish().catch(fail);
  };
  const skipIt = async (key: string) => {
    await write((init) => api.POST("/api/onboarding/skip", { body: { key }, ...init }));
    next();
  };
  const back = then
    ? () => {
        go(returnTo(then));
      }
    : previous && !previous.open
      ? () => {
          go(stepAddress(previous.id));
        }
      : null;
  return { next, skipIt, back, refused, fail };
}

function StepView({
  step,
  steps,
  at,
  then,
}: {
  step: SetupStep;
  steps: SetupStep[];
  at: number;
  then: string | undefined;
}) {
  const [done] = useStepsDone([step]);
  const { data: progress } = useQuery(onboardingQuery);
  const { next, skipIt, back, refused, fail } = useMoves(steps, at, then);
  // A step done, or skipped already, is only left as it is
  const skip = step.skip
    ? () => {
        if (done || progress?.marks[step.id] === "skipped") next();
        else skipIt(step.id).catch(fail);
      }
    : null;
  const Screen = step.screen;
  return (
    <SetupFrame at={at} total={steps.length} wide={step.wide} top={<Leave />}>
      <StepContext value={{ step, next, skip, back }}>
        <Screen />
        {refused && <Warning>{refused}</Warning>}
      </StepContext>
    </SetupFrame>
  );
}

/** `/setup/sign-in`: the step shown without a session, then on to where you stopped. */
export function OpenStep() {
  const router = useRouter();
  const steps = stepsForAll();
  const at = steps.findIndex((step) => step.open);
  const step = steps[at];
  if (!step) return <Navigate to="/" replace />;
  // On to "/": the step where you stopped, or the app once you finished (a passkey made again)
  const next = () => void router.navigate({ to: "/" });
  const Screen = step.screen;
  return (
    <SetupFrame at={at} total={steps.length} top={<span className="wordmark">jess</span>}>
      <StepContext value={{ step, next, skip: null, back: null }}>
        <Screen />
      </StepContext>
    </SetupFrame>
  );
}
