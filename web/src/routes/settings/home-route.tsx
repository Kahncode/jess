// Settings, Tools and models, Browse from home (setup-home-route.js; features §18b): its guide until its test passed, then
// how it does, and going out from the server only.

import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { GuideResults } from "@/components/guide";
import { Line, Lines, Warning } from "@/components/surfaces";
import { homeRouteGuide } from "@/guides/home-route";
import { PageFrame } from "@/routes/settings/connect-page";
import {
  type HomeRoute,
  type HomeRouteWrites,
  type HomeTest,
  isOnText,
  lastUsedText,
  useHomeRoute,
  useHomeRouteWrites,
} from "@/routes/settings/home-route-data";
import { HomeRouteGuide } from "@/routes/settings/home-route-guide";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";

/** What the test that turned it on found: the two addresses sites saw. */
export function Passed({ test }: { test: HomeTest }) {
  const { home_address: home, server_address: server } = test;
  const guide = homeRouteGuide(home ? { home, server: server ?? null } : null);
  return (
    <Section title="It works">
      <GuideResults test={guide.test} results={{ home: null }} />
    </Section>
  );
}

function Health({ route }: { route: HomeRoute }) {
  const format = useFormat();
  const seen = [
    route.home_address && `${route.home_address} from home`,
    route.server_address && `${route.server_address} from the server`,
  ].filter(Boolean);
  return (
    <Section title="Where I go out from">
      <Lines>
        <Line
          main={route.computer?.name ?? "Your computer"}
          note={`${isOnText(route)}. ${route.on ? "I go out from there" : "Until it is back, I go out from the server"}`}
        />
        <Line main="My searches and pages" note={lastUsedText(route, format)} />
        {seen.length > 0 && <Line main="What sites saw in the test" note={seen.join(", ")} />}
      </Lines>
    </Section>
  );
}

function TurnedOn({
  route,
  writes: { doing, refused, turnOff },
  onChange,
}: {
  route: HomeRoute;
  writes: HomeRouteWrites;
  onChange: () => void;
}) {
  const busy = doing ? true : undefined;
  return (
    <>
      <Health route={route} />
      {refused && <Warning>{refused}</Warning>}
      <div className="grid gap-2">
        <div className="flex flex-wrap gap-3">
          <Button action="edit" onClick={onChange}>
            Change the computer
          </Button>
          <Button action="close" aria-disabled={busy} onClick={() => void turnOff()}>
            Go out from the server only
          </Button>
        </div>
        <p className="small muted">
          On the server only, I leave your tailnet. jess-exit stays in Tailscale&apos;s list until
          you remove it there.
        </p>
      </div>
    </>
  );
}

export function HomeRoutePage() {
  const router = useRouter();
  const route = useHomeRoute();
  const writes = useHomeRouteWrites();
  const [changing, setChanging] = useState(false);
  if (!route) return null;
  const passed = writes.test?.problem === null ? writes.test : null;
  const leave = (
    <Button
      action="close"
      onClick={() => {
        setChanging(false);
      }}
    >
      Leave it
    </Button>
  );
  return (
    <PageFrame
      title="Browse from home"
      about="Sites and search engines often refuse servers. Through a computer at home they let me in, and I get no access to your home network. About 5 minutes, once."
      back="Tools and models"
      onBack={() => void router.navigate({ href: "/settings/tools-and-models" })}
    >
      {passed && <Passed test={passed} />}
      {route.turned_on && (!changing || passed) ? (
        <TurnedOn
          route={route}
          writes={writes}
          onChange={() => {
            writes.forgetTest();
            setChanging(true);
          }}
        />
      ) : (
        <HomeRouteGuide route={route} writes={writes} end={route.turned_on && leave} />
      )}
    </PageFrame>
  );
}
