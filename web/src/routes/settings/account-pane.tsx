// An account open in Settings, Connections (setup-connections.js, Google open), and Add a connection. What it may use has
// no switch: each comes with what it switches.

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Line, Lines, Warning } from "@/components/surfaces";
import type { Schemas } from "@/api/client";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import { Calendars } from "@/routes/connect/calendars";
import { accountName, type Connection, useForSpace } from "@/routes/connect/data";
import { useConnect } from "@/routes/connect/use-connect";
import { inSentence } from "@/routes/settings/device-names";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";

function MayUse({ account, elsewhere }: { account: Connection; elsewhere: boolean }) {
  const allowed = (permission: Schemas["Permission"], text: string) =>
    account.missing.includes(permission) ? "Left out" : text;
  const own = account.calendars.some(({ jess }) => jess);
  const lines = [
    ["Calendars", "Read every one, so your whole day counts", allowed("events_read", "Always on")],
    [
      `${JESS_CALENDAR} calendar`,
      "Write your planned tasks there",
      !own && elsewhere ? "In your other account" : allowed("jess_calendar", "Always on"),
    ],
    ["Travel time", "In your main calendar, marked busy", allowed("own_events_write", "Allowed")],
    ["Contacts", "Read only", allowed("contacts_read", "Allowed")],
  ] as const;
  return (
    <Section title="What I may use">
      <Lines>
        {lines.map(([name, note, state]) => (
          <Line
            key={name}
            main={name}
            note={note}
            end={<span className="small muted">{state}</span>}
          />
        ))}
      </Lines>
    </Section>
  );
}

function About({ account, name }: { account: Connection; name: string }) {
  const format = useFormat();
  const about = useForSpace(account.space_id);
  return (
    <div>
      <h2>{name}</h2>
      <p className="muted">
        {about}
        {account.last_read_at && ` Read ${inSentence(format.ago(account.last_read_at))}.`}
      </p>
      <p className="small muted">{account.name}</p>
    </div>
  );
}

export function AccountPane({
  account,
  elsewhere,
  onTest,
}: {
  account: Connection;
  /** Another account has the Jess calendar. */
  elsewhere: boolean;
  onTest: () => void;
}) {
  const { busy, refused, signIn } = useConnect(null);
  const name = accountName(account.kind);
  return (
    <section aria-label={name}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <About account={account} name={name} />
        <div className="flex flex-wrap items-center gap-2">
          {account.missing.length > 0 && (
            <Button
              action="connect"
              aria-disabled={busy ? true : undefined}
              onClick={() => void signIn(account.id)}
            >
              Sign in again
            </Button>
          )}
          <Button action="run" onClick={onTest}>
            Test again
          </Button>
        </div>
      </div>
      {refused && <Warning>{refused}</Warning>}
      <div className="two">
        <MayUse account={account} elsewhere={elsewhere} />
        <div className="page">
          <Calendars connection={account} />
          <Section title="What I asked Google for">
            <p>Read calendars, change events, read contacts. Nothing else.</p>
          </Section>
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
export function AddPane({ onGoogle, onMaps }: { onGoogle: () => void; onMaps: () => void }) {
  return (
    <section aria-label="Add a connection">
      <h2>Add a connection</h2>
      <Lines>
        <AddLine name="Google" note="Calendars and contacts" onAdd={onGoogle} />
        <AddLine name="Google Maps" note="Places, with a key of yours" onAdd={onMaps} />
      </Lines>
    </section>
  );
}
