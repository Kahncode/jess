// An account open in Connections (setup-connections.js, Google open), with how it is, Reconnect when its sign-in ended or
// is about to, what Jess may use, its mail (connect/account-mail.tsx), how far back it looks
// for people, its calendars, and Remove; and Add a connection. The rest of what it may use has no switch: each comes with
// what it switches.

import { Link } from "@tanstack/react-router";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Line, Lines, Warning } from "@/components/surfaces";
import { calendarApi } from "@/guides/google";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import { AccountMail } from "@/routes/connect/account-mail";
import { Calendars } from "@/routes/connect/calendars";
import { accountName, type Connection, useForSpace } from "@/routes/connect/data";
import { driveAsked, driveSaid, lacksDrive } from "@/routes/connect/drive-data";
import { PeopleBack } from "@/routes/connect/people-back";
import { addressOf, FIX, refusedSignIn, subOf, WHY } from "@/routes/settings/account-words";
import { ALONE } from "@/routes/settings/alone-data";
import { Said } from "@/routes/settings/parts";
import { Section } from "@/routes/settings/section";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useFormat } from "@/shell/format";

const UNTICKED = "That box was left unticked when you signed in";

function MayUse({ account, elsewhere }: { account: Connection; elsewhere: boolean }) {
  const line = (
    name: string,
    note: string,
    state: string,
    ...needs: readonly Schemas["Permission"][]
  ) =>
    needs.some((permission) => account.missing.includes(permission))
      ? { name, note: UNTICKED, state: "Not allowed" }
      : { name, note, state };
  const own = account.calendars.some(({ jess }) => jess);
  const jess = [`${JESS_CALENDAR} calendar`, "Write your planned tasks there"] as const;
  const lines = [
    line(
      "Calendars",
      "Read every one, so your whole day counts",
      "Always on",
      "calendars_list",
      "events_read",
    ),
    !own && elsewhere
      ? line(...jess, "In your other account")
      : line(...jess, "Always on", "jess_calendar"),
    line("Travel time", "In your main calendar, marked busy", "Allowed", "own_events_write"),
  ];
  const contacts = line("Contacts", "Read only", "Allowed", "contacts_read");
  const shown = ({ name, note, state }: typeof contacts) => (
    <Line key={name} main={name} note={note} end={<span className="small muted">{state}</span>} />
  );
  return (
    <Section title="What I may use">
      <Lines>
        {lines.map(shown)}
        <DriveLine account={account} />
        {shown(contacts)}
      </Lines>
    </Section>
  );
}

/** What it sees in Drive, and the page that changes it. */
function DriveLine({ account }: { account: Connection }) {
  const said = driveSaid(account.drive);
  return (
    <Line
      main="Drive"
      note={lacksDrive(account) ? `${said}. Google hasn't allowed it yet` : said}
      end={
        <Link
          className="link"
          aria-label="Change what I see in Drive"
          to="/settings/$page"
          params={{ page: "connections" }}
          search={{ open: account.id, drive: true }}
        >
          Change
        </Link>
      }
    />
  );
}

/** All that Google was asked for, with what is on. */
function askedFor({ mail: { choice }, drive }: Connection): string {
  const { on, send, organize } = choice;
  const mail = [
    "read mail",
    "write drafts",
    "make my labels",
    ...(send ? ["send mail"] : []),
    ...(organize ? ["label and archive"] : []),
  ];
  const all = [
    ...(on ? mail : []),
    "read calendars",
    "change events",
    ...driveAsked(drive),
    "read contacts",
  ].join(", ");
  return `${all.charAt(0).toUpperCase()}${all.slice(1)}. Nothing else.`;
}

/** Why it can't be read, what fixes it, and the page at Google when that is where. */
function Why({ account: { problem, project } }: { account: Connection }) {
  if (!problem) return null;
  const { text, href } = calendarApi(project);
  return (
    <p className="read">
      {WHY[problem]} {FIX[problem]}
      {problem === "api_switched_off" && (
        <>
          {" "}
          <a className="link" href={href} target="_blank" rel="noreferrer">
            {text}
          </a>
        </>
      )}
    </p>
  );
}

interface PaneProps {
  account: Connection;
  /** Another account has the Jess calendar. */
  elsewhere: boolean;
  /** Why the sign-in that just came back failed. */
  refused: string | undefined;
  onTest: () => void;
  onRemove: () => void;
}

/** Its name and how it is, with Reconnect when there is something to sign in for: also a box left unticked. */
function Head({ account, refused, onTest }: Pick<PaneProps, "account" | "refused" | "onTest">) {
  const format = useFormat();
  const about = useForSpace(account.space_id);
  const { id, health, missing, problem } = account;
  const { busy, said, reconnect } = useReconnect({ connection: id, problem });
  const address = addressOf(account);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>{accountName(account.kind)}</h2>
          {address && <p>{address}</p>}
          <p className="muted">{subOf(format, account, about)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(health !== "working" || missing.length > 0 || refused) && (
            <Button
              action="connect"
              variant="primary"
              disabled={busy}
              onClick={() => void reconnect()}
            >
              Reconnect
            </Button>
          )}
          {health !== "broken" && (
            <Button action="run" onClick={onTest}>
              Test again
            </Button>
          )}
        </div>
      </div>
      {refused && <Warning>{refusedSignIn(refused, account)}</Warning>}
      {said && <Said text={said} />}
    </>
  );
}

export function AccountPane({ account, elsewhere, refused, onTest, onRemove }: PaneProps) {
  return (
    <section aria-label={accountName(account.kind)}>
      <Head account={account} refused={refused} onTest={onTest} />
      <Why account={account} />
      <div className="two">
        <MayUse account={account} elsewhere={elsewhere} />
        <div className="page">
          <AccountMail account={account} from={null} />
          <PeopleBack account={account} />
          <Calendars connection={account} />
          <Section title="What I asked Google for">
            <p>{askedFor(account)}</p>
          </Section>
          <p>
            <Link
              className="link"
              to="/settings/$page"
              params={{ page: ALONE }}
              search={{ open: `google:${account.id}` }}
            >
              What I can do here without asking
            </Link>
          </p>
          <div>
            <Button action="delete" variant="delete" onClick={onRemove}>
              Remove
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}

function AddLine({ name, note, onAdd }: { name: string; note: string; onAdd: () => void }) {
  return (
    <button type="button" className="line link-line" onClick={onAdd}>
      <span>
        {name}
        <br />
        <span className="small muted">{note}</span>
      </span>
      <Icon name="right" />
    </button>
  );
}

/** Add a connection: every service there is a way to connect. */
export function AddPane({
  onGoogle,
  onMaps,
  onConfiguration,
}: {
  onGoogle: () => void;
  onMaps: () => void;
  onConfiguration: () => void;
}) {
  return (
    <section aria-label="Add a connection">
      <h2>Add a connection</h2>
      <Lines>
        <AddLine name="Google" note="Calendars, mail, files and contacts" onAdd={onGoogle} />
        <AddLine name="Google Maps" note="Places, with a key of yours" onAdd={onMaps} />
        <AddLine
          name="From a configuration"
          note="An MCP server another assistant uses"
          onAdd={onConfiguration}
        />
      </Lines>
    </section>
  );
}
