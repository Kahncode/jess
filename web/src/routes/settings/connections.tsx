// Settings, Connections (setup-connections.js): your accounts by space, with their health, beside the one open; then the
// keys and logins that belong to none. Connecting an account takes the page's place (connect-page.tsx); so does the
// checklist after a restore without the vault (reconnect.tsx).

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import type { ReactNode } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Dot, Warning } from "@/components/surfaces";
import {
  accountName,
  type Connection,
  connectingOf,
  connectionsQuery,
  healthOf,
  signInText,
} from "@/routes/connect/data";
import { type ConnectSearch, MAPS_KEY, NEW_GOOGLE } from "@/routes/connect/search";
import { AccountPane, AddPane } from "@/routes/settings/account-pane";
import { ConnectPage } from "@/routes/settings/connect-page";
import { isWaiting, type Secret, secretsQuery } from "@/routes/settings/connections-data";
import { MapsKeyPage } from "@/routes/settings/maps-key";
import { ReconnectPage } from "@/routes/settings/reconnect";
import { SecretPane } from "@/routes/settings/secret-pane";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

const ADD = "add";

function Row({
  name,
  note,
  end,
  current,
  onOpen,
}: {
  name: string;
  note?: string | undefined;
  end?: ReactNode;
  current: boolean;
  onOpen: () => void;
}) {
  return (
    <button
      type="button"
      className="list-row"
      aria-current={current ? "true" : undefined}
      onClick={onOpen}
    >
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

interface ListProps {
  /** The id open in the page. */
  open: string | undefined;
  onOpen: (id: string) => void;
}

function Accounts({ accounts, open, onOpen }: ListProps & { accounts: readonly Connection[] }) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  return spaces.map((space) => {
    const here = accounts.filter(({ space_id }) => space_id === space.id);
    if (!here.length) return null;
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
      </section>
    );
  });
}

function SecretList({ secrets, open, onOpen }: ListProps & { secrets: readonly Secret[] }) {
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

/** The page's address: what is open in it, whether a secret's new value is being typed, and how to change both. */
function useAddress() {
  const search: ConnectSearch & { replace?: boolean } = useSearch({ strict: false });
  const navigate = useNavigate();
  const show = (next: ConnectSearch & { replace?: boolean } = {}) => {
    void navigate({
      to: "/settings/$page",
      params: { page: "connections" },
      search: next,
      replace: next.open !== undefined && next.open === search.open,
    });
  };
  return { search, show };
}

export function ConnectionsPage() {
  const { search, show } = useAddress();
  const { data: secrets } = useQuery(secretsQuery);
  const { data: connections } = useQuery(connectionsQuery);
  if (!secrets || !connections) return null;
  const connecting = connectingOf(search, connections);
  if (connecting) return <ConnectPage connecting={connecting} onShow={show} />;
  if (search.open === MAPS_KEY)
    return (
      <MapsKeyPage
        onBack={() => {
          show();
        }}
        onDone={(id) => {
          show({ open: id });
        }}
      />
    );
  if (secrets.some(isWaiting)) return <ReconnectPage secrets={secrets} />;
  return <Panes secrets={secrets} connections={connections} />;
}

/** What is open beside the list: an account, a secret, or what can be added. */
function useOpened(secrets: readonly Secret[], connections: readonly Connection[]) {
  const { search } = useAddress();
  const replacing = search.replace === true;
  const adding = search.open === ADD;
  // Any secret, not only a listed one: "Reconnect" on a card opens a connection's
  const chosen =
    connections.find(({ id }) => id === search.open) ??
    secrets.find(({ id }) => id === search.open);
  // On a computer one is always open: the first, until another is chosen. Never in place of one to be replaced
  const first =
    connections.find((each) => each.problem === null) ?? secrets.find((each) => each.standalone);
  const id = (chosen ?? (replacing || adding ? undefined : first))?.id;
  return {
    id,
    adding,
    /** You opened it, rather than it being the first. */
    asked: chosen !== undefined || adding,
    replacing: chosen !== undefined && replacing,
    account: connections.find((each) => each.id === id),
    secret: secrets.find((each) => each.id === id),
  };
}

type Opened = ReturnType<typeof useOpened>;

function OpenPane({ opened, connections }: { opened: Opened; connections: Connection[] }) {
  const { show } = useAddress();
  const { adding, account, secret, replacing } = opened;
  if (adding)
    return (
      <AddPane
        onGoogle={() => {
          show({ open: NEW_GOOGLE });
        }}
        onMaps={() => {
          show({ open: MAPS_KEY });
        }}
      />
    );
  if (account)
    return (
      <AccountPane
        key={account.id}
        account={account}
        elsewhere={connections.some(
          (each) => each !== account && each.calendars.some(({ jess }) => jess),
        )}
        onTest={() => {
          show({ connected: account.id });
        }}
      />
    );
  if (!secret) return null;
  return (
    <SecretPane
      key={secret.id}
      secret={secret}
      replacing={replacing}
      onReplacing={(typing) => {
        show({ open: secret.id, ...(typing && { replace: true }) });
      }}
    />
  );
}

function Panes({ secrets, connections }: { secrets: Secret[]; connections: Connection[] }) {
  const { search, show } = useAddress();
  const opened = useOpened(secrets, connections);
  const list = {
    open: opened.id,
    onOpen: (id: string) => {
      show({ open: id });
    },
  };
  return (
    <div className="panes" data-open={opened.asked ? "entry" : "list"}>
      <div className="pane-list">
        {search.sign_in && <Warning>{signInText(search.sign_in)}</Warning>}
        <div className="none">
          <Button
            action="add"
            onClick={() => {
              list.onOpen(ADD);
            }}
          >
            Add a connection
          </Button>
        </div>
        <Accounts accounts={connections} {...list} />
        <SecretList secrets={secrets.filter((secret) => secret.standalone)} {...list} />
      </div>
      <div className="pane">
        <button
          type="button"
          className="link back"
          onClick={() => {
            show();
          }}
        >
          <Icon name="left" />
          Connections
        </button>
        <OpenPane opened={opened} connections={connections} />
      </div>
    </div>
  );
}
