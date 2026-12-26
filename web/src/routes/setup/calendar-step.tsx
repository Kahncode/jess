// Onboarding, Calendars and mail (setup-onboarding-1.js): why, then the guide to connect a Google account and its test, in the same
// step: the count doesn't move. Going through it again shows the accounts there are, with the mail of those
// without it, and goes on with one left unfinished.

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import type { SubmitEvent } from "react";

import { Card, Dot, Line, Lines, Warning } from "@/components/surfaces";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import { AccountMail } from "@/routes/connect/account-mail";
import { Blocked } from "@/routes/connect/blocked";
import {
  accountName,
  type Connecting,
  type Connection,
  connectingOf,
  connectionsQuery,
  isConnected,
  signInText,
  spaceChoices,
} from "@/routes/connect/data";
import { ConnectGuide } from "@/routes/connect/guide";
import { isWithoutMail } from "@/routes/connect/mail-data";
import { type ConnectSearch, NEW_GOOGLE } from "@/routes/connect/search";
import { AccountTest } from "@/routes/connect/test";
import { useConnect } from "@/routes/connect/use-connect";
import { Say, StepEnd } from "@/routes/setup/frame";
import { StepContext, useStep } from "@/routes/setup/step";
import { spacesQuery } from "@/shell/queries";

type Show = (search?: ConnectSearch) => void;

const ADD_ANOTHER = "Add another account";

const submits = (run: () => void) => (event: SubmitEvent<HTMLFormElement>) => {
  event.preventDefault();
  run();
};

/** The end of a page inside the step: Back goes to the step's start, and Add another account takes Skip's place, if given. */
function PartEnd({
  go,
  action,
  busy,
  onAnother,
  onBack,
}: {
  go: string;
  action?: "connect";
  busy?: boolean;
  onAnother?: () => void;
  onBack: (() => void) | null;
}) {
  const flow = useStep();
  const step = { ...flow.step, skip: onAnother ? { label: ADD_ANOTHER } : {} };
  return (
    <StepContext value={{ ...flow, step, skip: onAnother ?? flow.skip, back: onBack }}>
      <StepEnd
        go={go}
        {...(action && { action })}
        {...(busy !== undefined && { busy })}
        skipAction={onAnother ? "add" : "skip"}
      />
    </StepContext>
  );
}

function Accounts({ accounts }: { accounts: readonly Connection[] }) {
  return (
    <Lines>
      {accounts.map((account) => (
        <Line
          key={account.id}
          main={
            <span className="flex items-center gap-2">
              <Dot status={account.problem === null ? "done" : "failed"} />
              <span>
                {accountName(account.kind)}
                <br />
                <span className="small muted">{account.name}</span>
              </span>
            </span>
          }
        />
      ))}
    </Lines>
  );
}

/** Before the first account: what it reads and writes. */
function WhatItDoes() {
  return (
    <>
      <Lines>
        <Line
          main="I read every calendar in the account"
          note="So nothing is planned on top of a meeting"
        />
        <Line
          main={`I write to one new calendar, called ${JESS_CALENDAR}`}
          note="I leave your own events alone unless you say yes"
        />
        <Line
          main="Travel time goes in your main calendar"
          note="Marked busy, so nobody books you on the way"
        />
        <Line
          main="I read your mail and write drafts"
          note="Sending is off unless you turn it on. You can leave mail out"
        />
      </Lines>
      <p className="small muted">You sign in at Google. I never see your password.</p>
    </>
  );
}

function Start({
  connections,
  warning,
  from,
  onShow,
}: {
  connections: readonly Connection[];
  warning: string;
  from: string;
  onShow: Show;
}) {
  const { next, back } = useStep();
  const accounts = connections.filter(isConnected);
  const unfinished = connections.find((each) => !isConnected(each));
  const connect = () => {
    onShow({ open: unfinished?.id ?? NEW_GOOGLE });
  };
  return (
    <form className="contents" onSubmit={submits(accounts.length ? next : connect)}>
      <Say title="Connect your calendars and mail">
        I plan around what is already there, and find what needs you in your mail. You choose what I
        may do with it.
      </Say>
      {warning && <Warning>{warning}</Warning>}
      <Card>{accounts.length ? <Accounts accounts={accounts} /> : <WhatItDoes />}</Card>
      {accounts.filter(isWithoutMail).map((account) => (
        <AccountMail key={account.id} account={account} about={account.name} from={from} />
      ))}
      {accounts.length ? (
        <PartEnd go="Continue" onAnother={connect} onBack={back} />
      ) : (
        <StepEnd go="Connect Google" action="connect" />
      )}
    </form>
  );
}

function BlockedPart({
  connection,
  from,
  onBack,
}: {
  connection: Connection;
  from: string;
  onBack: () => void;
}) {
  const { busy, refused, signIn } = useConnect(from);
  return (
    <form className="contents" onSubmit={submits(() => void signIn(connection.id))}>
      <Say title="Connect a Google account">It isn&apos;t connected yet.</Say>
      <Blocked connection={connection} refused={refused} />
      <PartEnd go="Try again" action="connect" busy={busy} onBack={onBack} />
    </form>
  );
}

/** What is in, as far as the sign-in and the test tell. `works`: null while testing. */
function WhatIsIn({ connection, works }: { connection: Connection; works: boolean | null }) {
  if (!isConnected(connection) || connection.problem !== null)
    return <Say title="Almost there">I can&apos;t read your calendars yet.</Say>;
  const mail = connection.mail.choice.on && works !== false && !connection.missing.length;
  return (
    <Say title={mail ? "Your calendars and mail are in" : "Your calendars are in"}>
      From now on I plan around them.
    </Say>
  );
}

function TestPart({
  connecting: { connection, warning },
  from,
  onShow,
}: {
  connecting: Extract<Connecting, { view: "test" }>;
  from: string;
  onShow: Show;
}) {
  const { next } = useStep();
  return (
    <>
      <AccountTest key={connection.id} connection={connection} warning={warning} from={from}>
        {(works, body, again) => (
          <>
            <WhatIsIn connection={connection} works={works} />
            {body}
            {works === false && <div>{again}</div>}
          </>
        )}
      </AccountTest>
      {/* Its own form: the help beside what was found has one too */}
      <form className="contents" onSubmit={submits(next)}>
        <PartEnd
          go="Continue"
          onAnother={() => {
            onShow({ open: NEW_GOOGLE });
          }}
          onBack={() => {
            onShow();
          }}
        />
      </form>
    </>
  );
}

export function CalendarStep() {
  const search: ConnectSearch & { then?: string } = useSearch({ strict: false });
  const navigate = useNavigate();
  const { step } = useStep();
  const { data: connections } = useQuery(connectionsQuery);
  const { data: spaces } = useQuery(spacesQuery);
  if (!connections || !spaces) return null;
  const then = search.then === undefined ? {} : { then: search.then };
  const show: Show = (next = {}) => {
    void navigate({ to: "/setup/$step", params: { step: step.id }, search: { ...next, ...then } });
  };
  const start = () => {
    show();
  };
  const from = `/setup/${step.id}${then.then ? `?then=${encodeURIComponent(then.then)}` : ""}`;
  const connecting = connectingOf(search, connections);
  if (!connecting) {
    const warning = search.sign_in ? signInText(search.sign_in) : "";
    return <Start {...{ connections, warning, from }} onShow={show} />;
  }
  if (connecting.view === "blocked")
    return <BlockedPart connection={connecting.connection} from={from} onBack={start} />;
  if (connecting.view === "test")
    return <TestPart connecting={connecting} from={from} onShow={show} />;
  return (
    <>
      <Say title="Connect a Google account">
        About 5 minutes, once for each account. You can add the others later.
      </Say>
      <ConnectGuide
        {...connecting}
        spaces={spaceChoices(spaces)}
        from={from}
        onAdded={(id) => {
          show({ open: id });
        }}
        onBlocked={(id) => {
          show({ sign_in: "refused_by_organization", connection: id });
        }}
      >
        {(busy) => <PartEnd go="Sign in at Google" action="connect" busy={busy} onBack={start} />}
      </ConnectGuide>
    </>
  );
}
