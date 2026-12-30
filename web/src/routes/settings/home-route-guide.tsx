// The guide to go out from a computer at home (setup-home-route.js), in Settings and in the onboarding: the key first,
// then, once Jess is in your tailnet, the computers that offer themselves, then the test.

import { type ReactNode, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { GuideResults } from "@/components/guide";
import { Working } from "@/components/progress";
import { Segmented } from "@/components/segmented";
import { Dot, Line, Lines, Warning } from "@/components/surfaces";
import { homeRouteGuide } from "@/guides/home-route";
import { HelpedGuide } from "@/routes/chats/guide-help";
import type { HomeRoute, HomeRouteWrites } from "@/routes/settings/home-route-data";
import { Section } from "@/routes/settings/section";

const GUIDE = homeRouteGuide();
const KEY_STEP = 2;
const COMPUTER_STEP = 3;

/** In the key's place, once there is one: on its way in, or in. */
function KeyGiven({
  joined,
  onAnother,
  onLeave,
}: {
  joined: boolean;
  onAnother: () => void;
  onLeave: () => void;
}) {
  const actions = (
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      <LinkButton onClick={onAnother}>Use another key</LinkButton>
      <LinkButton onClick={onLeave}>Leave my tailnet</LinkButton>
    </div>
  );
  if (joined)
    return (
      <Lines>
        <Line
          wrap
          main={
            <span className="flex items-center gap-2">
              <Dot status="done" />
              I&apos;m in your tailnet
            </span>
          }
          end={actions}
        />
      </Lines>
    );
  return (
    <div className="grid justify-items-start gap-2">
      <Working words="Joining your tailnet. The first time takes a minute or two." />
      {actions}
    </div>
  );
}

function Computers({
  route: { joined, computers },
  chosen,
  onChoose,
}: {
  route: HomeRoute;
  chosen: string | undefined;
  onChoose: (address: string) => void;
}) {
  if (!joined)
    return <p className="muted">Your computers show here once I&apos;m in your tailnet.</p>;
  if (!computers.length)
    return (
      <p className="muted" role="status">
        No computer offers itself yet. Go through step 1 on yours, and it shows here by itself.
      </p>
    );
  return (
    <div>
      <Segmented
        label="The computer"
        segments={computers.map(({ address, name }) => ({ id: address, label: name }))}
        value={chosen ?? null}
        onChange={onChoose}
      />
    </div>
  );
}

/** The key's field, or what became of the key; and the computer chosen, or the first. */
function useProgress(route: HomeRoute) {
  const [another, setAnother] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const has = (address: string | null | undefined) =>
    route.computers.find((each) => each.address === address)?.address;
  return {
    asksKey: another || !(route.joined || route.joining),
    setAnother,
    chosen: has(picked) ?? has(route.computer?.address) ?? route.computers[0]?.address,
    setPicked,
  };
}

/** `end`: beside the test's button, such as leaving things as they are. */
export function HomeRouteGuide({
  route,
  writes,
  end,
}: {
  route: HomeRoute;
  writes: HomeRouteWrites;
  end?: ReactNode;
}) {
  const { asksKey, setAnother, chosen, setPicked } = useProgress(route);
  const { doing, refused, test, giveKey, tryComputer, turnOff } = writes;
  const busy = doing ? true : undefined;
  const problem = test?.problem ?? (route.joined || route.joining ? null : route.problem);
  const results = problem ? { home: problem } : null;
  const canTest = !asksKey && route.joined && !route.joining && chosen !== undefined;
  const submit = async (key: string, clear: () => void) => {
    if (canTest) await tryComputer(chosen);
    else if (asksKey && (await giveKey(key))) {
      clear();
      setAnother(false);
    }
  };
  const again = () => {
    setAnother(true);
  };
  return (
    <>
      <HelpedGuide
        guide={GUIDE}
        results={results}
        saved={
          asksKey
            ? {}
            : {
                key: (
                  <KeyGiven
                    joined={!route.joining}
                    onAnother={again}
                    onLeave={() => void turnOff()}
                  />
                ),
              }
        }
        inside={{
          [KEY_STEP]: asksKey && (
            <div className="flex flex-wrap gap-3">
              <Button type="submit" action="connect" variant="primary" aria-disabled={busy}>
                Join my tailnet
              </Button>
              {route.joined && (
                <Button
                  action="close"
                  onClick={() => {
                    setAnother(false);
                  }}
                >
                  Leave it
                </Button>
              )}
            </div>
          ),
          [COMPUTER_STEP]: <Computers route={route} chosen={chosen} onChoose={setPicked} />,
        }}
        onTest={({ key }, clear) => void submit(key, clear)}
        end={
          <div className="flex flex-wrap gap-3">
            {canTest && (
              <Button type="submit" action="run" variant="primary" aria-disabled={busy}>
                {GUIDE.test.button}
              </Button>
            )}
            {end}
          </div>
        }
      />
      {doing === "test" && <Working words="Going out from there. It can take a minute." />}
      {refused && <Warning>{refused}</Warning>}
      {results && (
        <Section title="Something is missing">
          <GuideResults test={GUIDE.test} results={results} />
        </Section>
      )}
    </>
  );
}
