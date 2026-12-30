// The list of Settings, Connections (setup-connections.js): your accounts by space, with their health, your other
// agents, with when each was last here, then the keys and logins that belong to none.

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Icon } from "@/components/icon";
import { Dot } from "@/components/surfaces";
import { accountName, type Connection, healthOf } from "@/routes/connect/data";
import { type AgentKey, lastHere, NEW_AGENT } from "@/routes/settings/agents-data";
import type { Secret } from "@/routes/settings/connections-data";
import { type Service, serviceHealth } from "@/routes/settings/services-data";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

function Row({
  icon,
  name,
  note,
  end,
  current,
  onOpen,
}: {
  icon?: ReactNode;
  name: string;
  note?: string | undefined;
  end?: ReactNode;
  current: boolean;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      className={icon ? "list-row ic" : "list-row"}
      aria-current={current ? "true" : undefined}
      onClick={onOpen}
    >
      {icon}
      <span>
        {name}
        {note && (
          <>
            <br />
            <span className="small muted">{note}</span>
          </>
        )}
      </span>
      {end}
    </button>
  );
}

function AccountRow({
  account,
  twin,
  current,
  onOpen,
}: {
  account: Connection;
  /** Another of its space has the same name: its address tells them apart. */
  twin: boolean;
  current: boolean;
  onOpen: () => void;
}) {
  const { status, text } = healthOf(account, useFormat());
  return (
    <Row
      name={accountName(account.kind)}
      note={twin && account.last_read_at ? account.name : undefined}
      current={current}
      onOpen={onOpen}
      end={
        <span className="small muted num flex items-center gap-2">
          <Dot status={status} />
          {text}
        </span>
      }
    />
  );
}

function ServiceRow({
  service,
  ...row
}: {
  service: Service;
  current: boolean;
  onOpen: () => void;
}) {
  const { status, text } = serviceHealth(service);
  return (
    <Row
      name={service.name}
      {...row}
      end={
        <span className="small muted flex items-center gap-2">
          <Dot status={status} />
          {text}
        </span>
      }
    />
  );
}

interface ListProps {
  /** The id open in the page. */
  open: string | undefined;
  onOpen: (id: string) => void;
}

export function Accounts({
  accounts,
  services,
  open,
  onOpen,
}: ListProps & { accounts: readonly Connection[]; services: readonly Service[] }) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  return spaces.map((space) => {
    const here = accounts.filter(({ space_id }) => space_id === space.id);
    const run = services.filter(({ space_id }) => space_id === space.id);
    if (!here.length && !run.length) return null;
    return (
      <section key={space.id} className="group" aria-label={space.name}>
        <span className="label">{space.name}</span>
        {here.map((account) => (
          <AccountRow
            key={account.id}
            account={account}
            twin={here.filter(({ kind }) => kind === account.kind).length > 1}
            current={account.id === open}
            onOpen={() => {
              onOpen(account.id);
            }}
          />
        ))}
        {run.map((service) => (
          <ServiceRow
            key={service.id}
            service={service}
            current={service.id === open}
            onOpen={() => {
              onOpen(service.id);
            }}
          />
        ))}
      </section>
    );
  });
}

/** The other agents you let in, and the way to let in another. */
export function AgentList({ agents, open, onOpen }: ListProps & { agents: readonly AgentKey[] }) {
  const format = useFormat();
  return (
    <section className="group" aria-label="Your other agents">
      <span className="label">Your other agents</span>
      {agents.map((agent) => (
        <Row
          key={agent.id}
          name={agent.name}
          current={agent.id === open}
          end={<span className="small muted num">{lastHere(agent, format)}</span>}
          onOpen={() => {
            onOpen(agent.id);
          }}
        />
      ))}
      <Row
        icon={<Icon name="plus" />}
        name="Let another agent in"
        current={open === NEW_AGENT}
        onOpen={() => {
          onOpen(NEW_AGENT);
        }}
      />
    </section>
  );
}

export function SecretList({ secrets, open, onOpen }: ListProps & { secrets: readonly Secret[] }) {
  return (
    <section className="group" aria-label="Keys and logins">
      <span className="label">Keys and logins</span>
      {secrets.map((secret) => (
        <Row
          key={secret.id}
          name={secret.name}
          current={secret.id === open}
          onOpen={() => {
            onOpen(secret.id);
          }}
        />
      ))}
      {!secrets.length && <p className="muted none">None yet. I ask for one when I need it.</p>}
    </section>
  );
}
