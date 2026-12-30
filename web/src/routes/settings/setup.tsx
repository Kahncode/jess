// Settings, You: its Setup part (setup-you.js). The steps you skipped, and after you finished, any step not done yet,
// each with Set up, which opens that step alone, then comes back here; and Go through it again, from the first step
// after signing in to the end.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";

import { Button, LinkButton } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { Section } from "@/routes/settings/parts";
import { stepAddress, useSetupSteps, useStepsDone } from "@/routes/setup/data";
import { onboardingQuery } from "@/routes/setup/progress";

const HERE = "/settings/you";

export function SetupPart() {
  const router = useRouter();
  const steps = useSetupSteps();
  const done = useStepsDone(steps ?? []);
  const { data: progress } = useQuery(onboardingQuery);
  if (!steps || !progress || done.includes(undefined)) return null;
  const go = (href: string) => () => void router.navigate({ href });
  const skipped = (id: string) => progress.marks[id] === "skipped";
  const left = steps.filter((step, i) => !done[i] && (skipped(step.id) || progress.finished_at));
  const first = steps.find((step) => !step.open);
  const last = progress.finished_at ? (
    <Line
      main={left.length ? "Everything else is done" : "Everything is done"}
      end={
        first && <LinkButton onClick={go(stepAddress(first.id))}>Go through it again</LinkButton>
      }
    />
  ) : (
    <Line
      main="You haven't finished setting up"
      end={<LinkButton onClick={go("/setup")}>Go on where you stopped</LinkButton>}
    />
  );
  return (
    <Section title="Setup">
      <Lines>
        {left.map((step) => (
          <Line
            key={step.id}
            main={step.title}
            note={skipped(step.id) ? "You skipped this one" : "Not set up yet"}
            end={
              <Button action="connect" small onClick={go(stepAddress(step.id, HERE))}>
                Set up
              </Button>
            }
          />
        ))}
        {last}
      </Lines>
    </Section>
  );
}
