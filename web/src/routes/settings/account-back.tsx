// Back from Google after signing in again (setup-0-google.js, Google reconnected; tech §5.1): Jess finds its calendar,
// reads what changed meanwhile, and says whether it plans again, or what is still wrong and the way on.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { Button } from "@/components/button";
import { Working } from "@/components/progress";
import { Lines, Warning } from "@/components/surfaces";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import { Calendars } from "@/routes/connect/calendars";
import { accountName, type Connection, useForSpace } from "@/routes/connect/data";
import { AccountPage, Check } from "@/routes/settings/account-parts";
import { FIX, WHY } from "@/routes/settings/account-words";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { Said } from "@/routes/settings/parts";
import { Section } from "@/routes/settings/section";
import { atGoogle, useReconnect } from "@/routes/settings/use-reconnect";

type CaughtUp = Schemas["CaughtUp"];
type Setup = Schemas["JessCalendarSetup"];

const STOPPED = { ...REFUSED, not_found: "This account was removed already." };

/** Once for each time you come back: neither a second look at the page nor a change elsewhere asks again. */
function useCaughtUp(id: string) {
  return useQuery({
    queryKey: ["caught-up", id],
    queryFn: () =>
      send((init) =>
        api.POST("/api/connections/{connection_id}/catch-up", {
          params: { path: { connection_id: id } },
          ...init,
        }),
      ),
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
}

function JessCalendar({ setup }: { setup: Setup }) {
  if (setup.state === "ready")
    return (
      <Check
        text={`I found the ${JESS_CALENDAR} calendar`}
        note="The one I had before. Your planned tasks are still in it"
      />
    );
  if (setup.state === "made")
    return (
      <Check
        text={`I made a new ${JESS_CALENDAR} calendar`}
        note="The one I had before is no longer in this account"
      />
    );
  if (setup.state === "problem" && setup.problem)
    return (
      <Check
        status="failed"
        text={`I can't reach the ${JESS_CALENDAR} calendar`}
        note={`${WHY[setup.problem.problem]} ${FIX[setup.problem.problem]}`}
      />
    );
  return null;
}

const listed = (names: string[]) =>
  names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1) ?? ""}` : names.join("");

function Changed({ found }: { found: CaughtUp }) {
  if (found.unread.length)
    return (
      <Check
        status="failed"
        text={`I can't read ${listed(found.unread)}`}
        note="Google doesn't give its events. I try again by myself"
      />
    );
  const events = `${String(found.changed)} event${found.changed === 1 ? "" : "s"}`;
  return (
    <Check
      text="Your calendars are up to date"
      note={
        found.changed ? `${events} changed while I was away` : "Nothing changed while I was away"
      }
    />
  );
}

/** What planning still waits for, in words; empty when it goes on. */
function waitsFor(found: CaughtUp, setup: Setup | null): string {
  const waits = [...found.waits_for, ...found.unread];
  if (setup?.state === "ask" || setup?.state === "problem") waits.push("my calendar");
  return listed(waits);
}

function useAnswerWhich(id: string, onDone: (setup: Setup) => void) {
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const answer = async (body: { use?: string; make_new: boolean }) => {
    setBusy(true);
    setRefused("");
    try {
      const { value } = await send((init) =>
        api.POST("/api/connections/{connection_id}/jess-calendar", {
          params: { path: { connection_id: id } },
          body,
          ...init,
        }),
      );
      onDone(value);
    } catch (error) {
      setRefused(refusalText(error, STOPPED));
    }
    setBusy(false);
  };
  return { busy, refused, answer };
}

/** Only you know which of these was Jess's. */
function Ask({ id, setup, onDone }: { id: string; setup: Setup; onDone: (setup: Setup) => void }) {
  const { busy, refused, answer } = useAnswerWhich(id, onDone);
  return (
    <Section title="Which one is my calendar?" about="I plan your tasks in it, and nothing else.">
      <Lines>
        {setup.candidates.map(({ calendar_id, name, why }) => (
          <Check
            key={calendar_id}
            status="soon"
            text={name}
            note={
              why === "name"
                ? "It has my name, but I can't tell if I made it"
                : "Another assistant like me made it"
            }
            end={
              <Button
                action="confirm"
                disabled={busy}
                aria-label={`Use this one: ${name}`}
                onClick={() => void answer({ use: calendar_id, make_new: false })}
              >
                Use this one
              </Button>
            }
          />
        ))}
      </Lines>
      <div>
        <Button action="add" disabled={busy} onClick={() => void answer({ make_new: true })}>
          Make a new one
        </Button>
      </div>
      {refused && <Warning>{refused}</Warning>}
    </Section>
  );
}

function Works({ found, onDone }: { found: CaughtUp; onDone: () => void }) {
  const [answered, setAnswered] = useState<Setup | null>(null);
  const setup = answered ?? found.jess_calendar ?? null;
  const waits = waitsFor(found, setup);
  return (
    <>
      <Section title="It works again">
        <Lines>
          {setup && <JessCalendar setup={setup} />}
          <Changed found={found} />
          {waits ? (
            <Check status="soon" text="I can't plan yet" note={`I wait for ${waits}`} />
          ) : (
            <Check text="I can plan again" note="Nothing was lost" />
          )}
        </Lines>
      </Section>
      {setup?.state === "ask" && (
        <Ask id={found.connection.id} setup={setup} onDone={setAnswered} />
      )}
      <Calendars connection={found.connection} />
      <div>
        <Button action="confirm" variant="primary" onClick={onDone}>
          Done
        </Button>
      </div>
    </>
  );
}

/** The sign-in holds, but something else stops the account. */
function StillWrong({
  problem,
  id,
  onAgain,
}: {
  problem: Schemas["Problem"];
  id: string;
  onAgain: () => void;
}) {
  const { busy, said, reconnect } = useReconnect({ connection: id, problem });
  const signsIn = atGoogle(problem);
  return (
    <>
      <Section title="It doesn't work yet">
        <Lines>
          <Check status="failed" text={WHY[problem]} note={FIX[problem]} />
        </Lines>
      </Section>
      {said && <Said text={said} />}
      <div>
        <Button
          action={signsIn ? "connect" : "run"}
          variant="primary"
          disabled={busy}
          onClick={() => {
            if (signsIn) void reconnect();
            else onAgain();
          }}
        >
          {signsIn ? "Reconnect" : "Try again"}
        </Button>
      </div>
    </>
  );
}

export function ReconnectedPage({ account, onDone }: { account: Connection; onDone: () => void }) {
  const { data, error, isFetching, refetch } = useCaughtUp(account.id);
  const again = () => void refetch();
  const about = useForSpace(account.space_id);
  return (
    <AccountPage
      title={accountName(account.kind)}
      sub={`${about} Signed in again just now.`.trim()}
      back="Connections"
      onBack={onDone}
    >
      {isFetching && <Working words="Reading what changed while I was away" />}
      {!isFetching && error && (
        <>
          <Warning>{refusalText(error, STOPPED)}</Warning>
          <div>
            <Button action="run" variant="primary" onClick={again}>
              Try again
            </Button>
          </div>
        </>
      )}
      {!isFetching &&
        data &&
        (data.value.problem ? (
          <StillWrong problem={data.value.problem.problem} id={account.id} onAgain={again} />
        ) : (
          <Works found={data.value} onDone={onDone} />
        ))}
    </AccountPage>
  );
}
