// An account open in Connections (setup-connections.js, Google open): how it is, with Reconnect when its sign-in ended
// or is about to, what Jess may use, its calendars, and Remove. Read only: nothing here is a setting yet.

import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { CALENDAR_API } from "@/guides/google";
import { useAssistant } from "@/lib/theme";
import { Calendars } from "@/routes/settings/account-parts";
import {
  addressOf,
  FIX,
  labelOf,
  refusedSignIn,
  subOf,
  WHY,
} from "@/routes/settings/account-words";
import type { Account } from "@/routes/settings/connections-data";
import { Said } from "@/routes/settings/parts";
import { Section } from "@/routes/settings/section";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useFormat } from "@/shell/format";

type Permission = Account["granted"][number];

// The one with no name is Jess's own calendar, named after the assistant
const MAY_USE: readonly { name: string | null; note: string; needs: readonly Permission[] }[] = [
  {
    name: "Calendars",
    note: "Read every one, so your whole day counts",
    needs: ["calendars_list", "events_read"],
  },
  { name: null, note: "Write your planned tasks there", needs: ["jess_calendar"] },
  { name: "Travel time", note: "In your main calendar, marked busy", needs: ["own_events_write"] },
  { name: "Contacts", note: "Read only", needs: ["contacts_read"] },
];
const UNTICKED = "That box was left unticked when you signed in";

function MayUse({ account }: { account: Account }) {
  const assistant = useAssistant().name;
  const allowed = (needs: readonly Permission[]) =>
    needs.every((permission) => account.granted.includes(permission));
  return (
    <Section title="What I may use">
      <Lines>
        {MAY_USE.map(({ name, note, needs }) => (
          <Line
            key={name}
            main={name ?? `${assistant} calendar`}
            note={allowed(needs) ? note : UNTICKED}
            end={
              <span className="small muted">{allowed(needs) ? "Always on" : "Not allowed"}</span>
            }
          />
        ))}
      </Lines>
    </Section>
  );
}

/** Why it can't be read, what fixes it, and the page at Google when that is where. */
function Why({ account }: { account: Account }) {
  const { problem, project } = account;
  if (!problem) return null;
  return (
    <p className="read">
      {WHY[problem]} {FIX[problem]}
      {problem === "api_switched_off" && (
        <>
          {" "}
          <a
            className="link"
            href={`${CALENDAR_API.href}${project ? `?project=${encodeURIComponent(project)}` : ""}`}
            target="_blank"
            rel="noreferrer"
          >
            {CALENDAR_API.text}
          </a>
        </>
      )}
    </p>
  );
}

interface PaneProps {
  account: Account;
  /** The name of its space. */
  space: string | undefined;
  /** Why the sign-in that just came back failed. */
  refused: string | undefined;
  onRemove: () => void;
}

/** Its name and how it is, with Reconnect when there is something to sign in for: also a box left unticked. */
function Head({ account, space, refused }: Omit<PaneProps, "onRemove">) {
  const format = useFormat();
  const { id, health, missing, problem } = account;
  const { busy, said, reconnect } = useReconnect({ connection: id, problem });
  const address = addressOf(account);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>{labelOf(account)}</h2>
          {address && <p>{address}</p>}
          <p className="muted">{subOf(format, account, space)}</p>
        </div>
        {(health !== "working" || missing.length > 0 || refused) && (
          <Button
            action="connect"
            variant="primary"
            disabled={busy}
            onClick={() => void reconnect()}
          >
            {account.signed_in ? "Reconnect" : "Sign in at Google"}
          </Button>
        )}
      </div>
      {refused && <Warning>{refusedSignIn(refused, account)}</Warning>}
      {said && <Said text={said} />}
    </>
  );
}

export function AccountPane({ account, onRemove, ...head }: PaneProps) {
  return (
    <section aria-label={labelOf(account)}>
      <Head account={account} {...head} />
      <Why account={account} />
      <div className="two">
        {account.signed_in && <MayUse account={account} />}
        <div className="page">
          <Calendars account={account} />
          <Section title="What I asked Google for">
            <p>Read calendars, change events, read contacts. Nothing else.</p>
          </Section>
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
