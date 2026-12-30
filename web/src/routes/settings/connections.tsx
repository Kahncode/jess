// Settings, Connections (setup-connections.js): the list (connections-list.tsx) beside the account, the service, the
// other agent of yours (agent-open.tsx) or the secret open.
// Connecting an account takes the page's place (connect-page.tsx); so do an account signed in to again (account-back.tsx),
// one about to be removed (account-remove.tsx), the Google Maps key's setup (maps-key.tsx), and the checklist after a
// restore without the vault (reconnect.tsx).

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import {
  type Connection,
  connectionsQuery,
  isConnected,
  settingUp,
  signInText,
} from "@/routes/connect/data";
import { MAPS_KEY, NEW_GOOGLE } from "@/routes/connect/search";
import { ReconnectedPage } from "@/routes/settings/account-back";
import { AccountPane } from "@/routes/settings/account-pane";
import { RemovePage } from "@/routes/settings/account-remove";
import { AddPane } from "@/routes/settings/add-pane";
import { OpenAgent } from "@/routes/settings/agent-open";
import { type AgentKey, agentsQuery, NEW_AGENT } from "@/routes/settings/agents-data";
import { ConnectPage } from "@/routes/settings/connect-page";
import { DrivePage } from "@/routes/settings/drive-page";
import {
  accountOf,
  isWaiting,
  type Secret,
  secretsQuery,
  serviceOf,
} from "@/routes/settings/connections-data";
import { Accounts, AgentList, SecretList } from "@/routes/settings/connections-list";
import { FoundPane } from "@/routes/settings/found-pane";
import { MapsKeyPage } from "@/routes/settings/maps-key";
import { ReconnectPage } from "@/routes/settings/reconnect";
import { SecretPane } from "@/routes/settings/secret-pane";
import { ServicePane } from "@/routes/settings/service-pane";
import { type Service, servicesQuery } from "@/routes/settings/services-data";
import type { SettingsSearch } from "@/shell/settings-routes";

const ADD = "add";

interface Held {
  secrets: readonly Secret[];
  connections: readonly Connection[];
  agents: readonly AgentKey[];
  services: readonly Service[];
}
type Show = (next?: SettingsSearch) => void;
interface Address {
  search: SettingsSearch;
  show: Show;
}

/** The page's address: what is open in it, and how to change it. A secret of an account opens the account. */
function useAddress({ secrets = [], connections = [], services = [] }: Partial<Held>): Address {
  const asked: SettingsSearch = useSearch({ strict: false });
  const navigate = useNavigate();
  const show: Show = (next = {}) => {
    void navigate({
      to: "/settings/$page",
      params: { page: "connections" },
      search: next,
      replace: next.open !== undefined && next.open === asked.open && !next.remove,
    });
  };
  const secret = secrets.find(({ id }) => id === asked.open);
  const account =
    secret &&
    [...connections, ...services].find(({ id }) => id === (accountOf(secret) ?? serviceOf(secret)));
  return { search: account ? { open: account.id } : asked, show };
}

/** What is open beside the list: an account, a service, another agent, a secret, or what can be added. */
function openedIn({ secrets, connections, services, agents }: Held, search: SettingsSearch) {
  const replacing = search.replace === true;
  const adding = search.open === ADD;
  const { found } = search;
  const lettingIn = search.open === NEW_AGENT;
  const asked = search.open ?? search.server ?? search.connection;
  const chosen = [...connections, ...services, ...agents, ...secrets].find(
    ({ id }) => id === asked,
  );
  // On a computer one is always open: an account that fails, else the first. Never in place of one to be replaced
  const accounts = connections.filter(isConnected);
  const first =
    accounts.find(({ health }) => health === "broken") ??
    accounts[0] ??
    services[0] ??
    secrets.find((each) => each.standalone);
  const id = (chosen ?? (replacing || adding || found || lettingIn ? undefined : first))?.id;
  return {
    id: lettingIn ? NEW_AGENT : id,
    adding,
    found,
    lettingIn,
    /** You opened it, rather than it being the first. */
    asked: chosen !== undefined || adding || lettingIn || found !== undefined,
    replacing: chosen !== undefined && replacing,
    account: connections.find((each) => each.id === id),
    service: services.find((each) => each.id === id),
    agent: agents.find((each) => each.id === id),
    secret: secrets.find((each) => each.id === id),
  };
}

type Opened = ReturnType<typeof openedIn>;

function OpenPane({
  opened,
  connections,
  search,
  show,
}: Address & { opened: Opened; connections: readonly Connection[] }) {
  const { adding, found, lettingIn, account, service, agent, secret, asked, replacing } = opened;
  const openService = (id: string) => {
    show({ server: id });
  };
  if (found)
    return (
      <FoundPane
        key={found}
        id={found}
        onOpen={openService}
        onAgain={() => {
          show({ open: ADD });
        }}
      />
    );
  if (adding)
    return (
      <AddPane
        onFound={(id) => {
          show({ found: id });
        }}
        onOpen={openService}
        onGoogle={() => {
          show({ open: NEW_GOOGLE });
        }}
        onMaps={() => {
          show({ open: MAPS_KEY });
        }}
      />
    );
  if (lettingIn || agent) return <OpenAgent agent={agent} onShow={show} />;
  if (account)
    return (
      <AccountPane
        key={account.id}
        account={account}
        elsewhere={connections.some(
          (each) => each !== account && each.calendars.some(({ jess }) => jess),
        )}
        refused={asked ? search.sign_in : undefined}
        onTest={() => {
          show({ connected: account.id });
        }}
        onRemove={() => {
          show({ open: account.id, remove: true });
        }}
      />
    );
  if (service)
    return (
      <ServicePane
        key={service.id}
        service={service}
        back={asked ? search.sign_in : undefined}
        justNow={search.server === service.id && !search.sign_in}
        onDone={() => {
          show();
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

function Panes({ held, search, show }: Address & { held: Held }) {
  const { secrets, connections, services, agents } = held;
  const opened = openedIn(held, search);
  const list = {
    open: opened.id,
    onOpen: (id: string) => {
      show({ open: id });
    },
  };
  return (
    <div className="panes" data-open={opened.asked ? "entry" : "list"}>
      <div className="pane-list">
        {search.sign_in && !opened.asked && <Warning>{signInText(search.sign_in)}</Warning>}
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
        <Accounts accounts={connections} services={services} {...list} />
        <AgentList agents={agents} {...list} />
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
        <OpenPane opened={opened} connections={connections} search={search} show={show} />
      </div>
    </div>
  );
}

function Page({ held, search, show }: Address & { held: Held }) {
  const { connections, secrets, services } = held;
  const done = () => {
    show();
  };
  const back = connections.find(({ id }) => id === search.reconnected);
  if (back) return <ReconnectedPage key={back.id} account={back} onDone={done} />;
  const leaving = search.remove && connections.find(({ id }) => id === search.open);
  if (leaving)
    return (
      <RemovePage
        key={leaving.id}
        account={leaving}
        onKeep={() => {
          show({ open: leaving.id });
        }}
        onRemoved={done}
      />
    );
  const drive = search.drive && connections.find(({ id }) => id === search.open);
  if (drive && isConnected(drive))
    return (
      <DrivePage
        key={drive.id}
        account={drive}
        refused={search.sign_in}
        signedIn={search.connected === drive.id}
        onBack={() => {
          show({ open: drive.id });
        }}
      />
    );
  const connecting = settingUp(search, connections);
  if (connecting) return <ConnectPage connecting={connecting} onShow={show} />;
  if (search.open === MAPS_KEY)
    return (
      <MapsKeyPage
        onBack={done}
        onDone={(id) => {
          show({ open: id });
        }}
      />
    );
  // Unless a sign-in just came back, refused: the account says why. A service's own page takes its key back
  const atService = services.some(({ id }) => id === (search.open ?? search.server));
  if (secrets.some(isWaiting) && !search.sign_in && !atService)
    return <ReconnectPage secrets={[...secrets]} />;
  return <Panes held={held} search={search} show={show} />;
}

export function ConnectionsPage() {
  const { data: secrets } = useQuery(secretsQuery);
  const { data: connections } = useQuery(connectionsQuery);
  const { data: agents } = useQuery(agentsQuery);
  const { data: services } = useQuery(servicesQuery);
  // Read here, with the data: a new account's address never meets the accounts of before it
  const address = useAddress({
    ...(secrets && { secrets }),
    ...(connections && { connections }),
    ...(services && { services }),
  });
  if (!secrets || !connections || !services || !agents) return null;
  return <Page held={{ secrets, connections, services, agents }} {...address} />;
}
