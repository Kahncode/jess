// Onboarding, Browse from home (setup-onboarding-2.js): what it changes, then its guide in the same step, as for calendars.
// Optional: without it, everything goes out from the server.

import { type SubmitEvent, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { Card, Line, Lines } from "@/components/surfaces";
import { Passed } from "@/routes/settings/home-route";
import {
  type HomeRoute,
  isOnText,
  useHomeRoute,
  useHomeRouteWrites,
} from "@/routes/settings/home-route-data";
import { HomeRouteGuide } from "@/routes/settings/home-route-guide";
import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";

const submits = (run: () => void) => (event: SubmitEvent<HTMLFormElement>) => {
  event.preventDefault();
  run();
};

function Start({ route, onSetUp }: { route: HomeRoute; onSetUp: () => void }) {
  const { next } = useStep();
  return (
    <form className="contents" onSubmit={submits(route.turned_on ? next : onSetUp)}>
      <Say title="Let me browse from your home">
        Optional. I search the web from your server, and many sites refuse servers. You already use
        Tailscale, so a computer at home can pass that traffic on.
      </Say>
      <Card>
        <Lines>
          {route.turned_on && (
            <Line main={`I go out from ${route.computer?.name ?? "home"}`} note={isOnText(route)} />
          )}
          <Line main="Your home network" note="I get no access to it, nor to your other devices" />
          <Line main="When that computer is off" note="I go out from the server, as before" />
          {!route.turned_on && <Line main="It takes" note="About 5 minutes" />}
        </Lines>
      </Card>
      {route.turned_on ? <StepEnd go="Continue" /> : <StepEnd go="Set it up" action="connect" />}
    </form>
  );
}

export function HomeRouteStep() {
  const { skip } = useStep();
  const route = useHomeRoute();
  const writes = useHomeRouteWrites();
  const [settingUp, setSettingUp] = useState(false);
  if (!route) return null;
  if (!settingUp || route.turned_on)
    return (
      <>
        {writes.test?.problem === null && <Passed test={writes.test} />}
        <Start
          route={route}
          onSetUp={() => {
            setSettingUp(true);
          }}
        />
      </>
    );
  return (
    <>
      <Say title="Browse from home">About 5 minutes, once.</Say>
      <HomeRouteGuide route={route} writes={writes} />
      <div className="end">
        {skip && (
          <Button action="skip" onClick={skip}>
            Skip for now
          </Button>
        )}
        <span className="grow" />
        <LinkButton
          onClick={() => {
            setSettingUp(false);
          }}
        >
          Back
        </LinkButton>
      </div>
    </>
  );
}
