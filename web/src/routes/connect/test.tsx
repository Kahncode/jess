// What works in an account just signed in to, and what is missing with the way to fix it (setup-0-google.js, Google
// connected and Google, a part missing), then its calendars. When a calendar may be Jess's, you say which.

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Findings } from "@/components/guide";
import { Working } from "@/components/progress";
import { Line, Lines, Warning } from "@/components/surfaces";
import { type GoogleGuide, googleGuide } from "@/guides/google";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import { HelpBeside } from "@/routes/chats/guide-help";
import { Calendars } from "@/routes/connect/calendars";
import { aheadQuery, type Connection } from "@/routes/connect/data";
import { type FoundLine, linesOf, titleOf } from "@/routes/connect/found";
import { PeopleBack } from "@/routes/connect/people-back";
import { useChecks } from "@/routes/connect/use-checks";
import { useConnect } from "@/routes/connect/use-connect";
import { Section } from "@/routes/settings/section";

const WHY: Record<Schemas["WhyAsk"], string> = {
  name: `It is called ${JESS_CALENDAR}, but nothing in it says that I made it`,
  another_jess: "Another assistant like me made it: one you had before, or have elsewhere",
};

/** What to press when none of the calendars there is Jess's. */
function NoneIsMine({ only, onMake }: { only: boolean; onMake: () => void }) {
  return (
    <Line
      wrap
      main={only ? "It isn't" : "None of these"}
      note={`I make a new one, called ${JESS_CALENDAR}, and leave what is there alone`}
      end={
        <Button action="add" onClick={onMake}>
          Make a new one
        </Button>
      }
    />
  );
}

/** Is one of these mine? Nothing is used, and none is made, before you say. */
function WhichIsMine({
  candidates,
  onSay,
}: {
  candidates: readonly Schemas["Candidate"][];
  onSay: (answer: Schemas["YourAnswer"]) => void;
}) {
  return (
    <Section
      title={candidates.length === 1 ? "Is this my calendar?" : "Is one of these my calendar?"}
      about="I plan your tasks in a calendar of my own, and may change everything in it."
    >
      <Lines>
        {candidates.map(({ calendar_id, name, why }) => (
          <Line
            key={calendar_id}
            wrap
            main={name}
            note={WHY[why]}
            end={
              <Button
                action="confirm"
                aria-label={`Use it: ${name}`}
                onClick={() => {
                  onSay({ use: calendar_id, make_new: false });
                }}
              >
                Use it
              </Button>
            }
          />
        ))}
        <NoneIsMine
          only={candidates.length === 1}
          onMake={() => {
            onSay({ make_new: true });
          }}
        />
      </Lines>
    </Section>
  );
}

/** What the test found, with the guide's help until all works. */
function FoundWithHelp({
  guide,
  lines,
  why,
  works,
  children,
}: {
  guide: GoogleGuide;
  lines: readonly FoundLine[];
  /** Why the sign-in or the test itself failed. */
  why: string;
  works: boolean;
  children: ReactNode;
}) {
  const said = [why, lines.map(({ text }) => text).join(". ")].filter(Boolean).join(" ");
  // You come here from the sign-in, the last step
  const step = lines.find((line) => line.step !== null)?.step ?? guide.steps.length;
  return (
    <HelpBeside guide={guide} step={step} lastTest={said.slice(0, 1000) || null} works={works}>
      {why && <Warning>{why}</Warning>}
      {children}
    </HelpBeside>
  );
}

export interface AccountTestProps {
  connection: Connection;
  /** Why the last sign-in failed. */
  warning: string;
  /** The page to come back to from Google, null for Settings. */
  from: string | null;
  /** The page around it, by whether all works: null while testing. */
  children: (works: boolean | null, body: ReactNode, again: ReactNode) => ReactNode;
}

export function AccountTest({ connection, warning, from, children }: AccountTestProps) {
  const { checked, busy, refused, again, say } = useChecks(connection.id);
  const { data: accounts } = useQuery(aheadQuery);
  const signIn = useConnect(from);
  const ahead = accounts?.find((each) => each.connection_id === connection.id)?.events ?? null;
  const guide = googleGuide(connection.kind, {
    address: "",
    project: connection.project,
    mail: connection.mail.choice.on,
  });
  const lines = checked ? linesOf(guide, checked, connection, ahead) : [];
  const asked = checked?.jessCalendar?.state === "ask" ? checked.jessCalendar.candidates : [];
  // One button is enough: a sign-in asks for everything again
  const first = lines.find((line) => line.again)?.id;
  const signInAgain = (
    <Button
      action="connect"
      aria-disabled={signIn.busy ? true : undefined}
      onClick={() => void signIn.signIn(connection.id)}
    >
      Sign in again
    </Button>
  );
  const shown = lines.map((line) => ({ ...line, end: line.id === first && signInAgain }));
  const why = signIn.refused || refused || warning;
  const works = checked ? lines.every(({ ok }) => ok) && !asked.length : refused ? false : null;
  const body = (
    <>
      <FoundWithHelp guide={guide} lines={lines} why={why} works={works !== false && !why}>
        {busy && <Working words="Testing the account" />}
        {checked && (
          <Section title={titleOf(lines)}>
            <Findings found={shown} />
          </Section>
        )}
      </FoundWithHelp>
      {asked.length > 0 && <WhichIsMine candidates={asked} onSay={say} />}
      <PeopleBack account={connection} />
      <Calendars connection={connection} />
    </>
  );
  return children(
    works,
    body,
    <Button
      action="run"
      aria-disabled={busy ? true : undefined}
      onClick={() => {
        if (!busy) again();
      }}
    >
      Test again
    </Button>,
  );
}
