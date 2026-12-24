// Settings, Connections (setup-connections.js): the accounts by space, each with how it is, then the keys and logins that
// belong to no connection, beside the one open. An account's sign-in comes back here (jess/api/oauth.py), and asking to
// remove one opens in its place. After a restore without the vault, the reconnect checklist takes the page
// (reconnect.tsx).

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";

import { Icon } from "@/components/icon";
import { Dot, Warning } from "@/components/surfaces";
import { ReconnectedPage } from "@/routes/settings/account-back";
import { GuidePage } from "@/routes/settings/account-guide";
import { AccountPane } from "@/routes/settings/account-pane";
import { RemovePage } from "@/routes/settings/account-remove";
import { addressOf, healthOf, labelOf, refusedSignIn } from "@/routes/settings/account-words";
import {
  type Account,
  accountOf,
  connectionsQuery,
  isWaiting,
  type Secret,
  secretsQuery,
} from "@/routes/settings/connections-data";
import { ReconnectPage } from "@/routes/settings/reconnect";
import { SecretPane } from "@/routes/settings/secret-pane";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import type { SettingsSearch } from "@/shell/settings-routes";

/** The page's address: what is open in it, and how to change it. */
function useAddress() {
  const search: SettingsSearch = useSearch({ strict: false });
  const navigate = useNavigate();
  const show = (next: SettingsSearch = {}) => {
    void navigate({
      to: "/settings/$page",
      params: { page: "connections" },
      search: next,
      replace: next.open !== undefined && next.open === search.open && !next.remove,
    });
  };
  return { search, show };
}

type Address = ReturnType<typeof useAddress>;

interface Held {
  accounts: Account[];
  secrets: Secret[];
  spaces: { id: string; name: string }[];
}

function AccountRow({
  account,
  twin,
  on,
  onOpen,
}: {
  account: Account;
  /** Another is called the same: its address tells them apart. */
  twin: boolean;
  on: boolean;
  onOpen: () => void;
}) {
  const { status, text } = healthOf(useFormat(), account);
  const address = twin && addressOf(account);
  return (
    <button
      type="button"
      className="list-row"
      aria-current={on ? "true" : undefined}
      onClick={onOpen}
    >
      <span className="min-w-0">
        {labelOf(account)}
        {address && (
          <>
            <br />
            <span className="small muted">{address}</span>
          </>
        )}
      </span>
      <span className="small flex items-center gap-2">
        <Dot status={status} />
        {text}
      </span>
    </button>
  );
}

function AccountGroups({
  held,
  open,
  show,
}: { held: Held; open: Account | undefined } & Pick<Address, "show">) {
  const labels = held.accounts.map(labelOf);
  return held.spaces.map((space) => {
    const accounts = held.accounts.filter((account) => account.space_id === space.id);
    if (!accounts.length) return null;
    return (
      <section key={space.id} className="group" aria-label={space.name}>
        <span className="label">{space.name}</span>
        {accounts.map((account) => (
          <AccountRow
            key={account.id}
            account={account}
            twin={labels.filter((label) => label === labelOf(account)).length > 1}
            on={account === open}
            onOpen={() => {
              show({ open: account.id });
            }}
          />
        ))}
      </section>
    );
  });
}

function SecretList({
  secrets,
  open,
  onOpen,
}: {
  secrets: Secret[];
  open: Secret | undefined;
  onOpen: (secret: Secret) => void;
}) {
  return (
    <section className="group" aria-label="Keys and logins">
      <span className="label">Keys and logins</span>
      {secrets.map((secret) => (
        <button
          key={secret.id}
          type="button"
          className="list-row"
          aria-current={secret === open ? "true" : undefined}
          onClick={() => {
            onOpen(secret);
          }}
        >
          <span>{secret.name}</span>
        </button>
      ))}
      {!secrets.length && <p className="muted none">None yet. I ask for one when I need it.</p>}
    </section>
  );
}

function BackToList({ onBack }: { onBack: () => void }) {
  return (
    <button type="button" className="link back" onClick={onBack}>
      <Icon name="left" />
      Connections
    </button>
  );
}

/** What the address opens: an account, by its id or one of its secrets', or a key. */
function chosenIn({ accounts, secrets }: Held, search: SettingsSearch) {
  const id = search.open ?? search.connected ?? search.connection;
  const secret = secrets.find((each) => each.id === id);
  const account = accounts.find((each) => each.id === (secret ? accountOf(secret) : id));
  return { account, secret: account ? undefined : secret };
}

/** On a computer one is always open: what fails, else the first. Never in place of a key to be replaced. */
function openIn(held: Held, search: SettingsSearch) {
  const chosen = chosenIn(held, search);
  if (chosen.account ?? chosen.secret ?? search.replace)
    return { ...chosen, chosen: chosen.account ?? chosen.secret };
  const account = held.accounts.find((each) => each.health === "broken") ?? held.accounts[0];
  const secret = account ? undefined : held.secrets.find((each) => each.standalone);
  return { account, secret, chosen: undefined };
}

function Panes({ held, search, show }: { held: Held } & Address) {
  const { account, secret, chosen } = openIn(held, search);
  const refused = search.sign_in;
  return (
    <div className="panes" data-open={chosen ? "entry" : "list"}>
      <div className="pane-list">
        {refused && !chosen && <Warning>{refusedSignIn(refused, undefined)}</Warning>}
        <AccountGroups held={held} open={account} show={show} />
        <SecretList
          secrets={held.secrets.filter((each) => each.standalone)}
          open={secret}
          onOpen={({ id }) => {
            show({ open: id });
          }}
        />
      </div>
      <div className="pane">
        <BackToList
          onBack={() => {
            show();
          }}
        />
        {account && (
          <AccountPane
            key={account.id}
            account={account}
            space={held.spaces.find((space) => space.id === account.space_id)?.name}
            refused={chosen ? refused : undefined}
            onRemove={() => {
              show({ open: account.id, remove: true });
            }}
          />
        )}
        {secret && (
          <SecretPane
            key={secret.id}
            secret={secret}
            replacing={secret === chosen && search.replace === true}
            onReplacing={(typing) => {
              show({ open: secret.id, ...(typing && { replace: true }) });
            }}
          />
        )}
      </div>
    </div>
  );
}

/** One page about an account, in the place of the list; undefined when the address asks for none. */
function accountPage(held: Held, { search, show }: Address) {
  const spaceOf = (account: Account) =>
    held.spaces.find((space) => space.id === account.space_id)?.name;
  const back = held.accounts.find((each) => each.id === search.reconnected);
  if (back)
    return (
      <ReconnectedPage
        key={back.id}
        account={back}
        space={spaceOf(back)}
        onDone={() => {
          show();
        }}
      />
    );
  const { account } = chosenIn(held, search);
  if (account && search.sign_in === "client_refused")
    return (
      <GuidePage
        key={account.id}
        account={account}
        onBack={() => {
          show();
        }}
      />
    );
  if (account && search.remove)
    return (
      <RemovePage
        key={account.id}
        account={account}
        space={spaceOf(account)}
        onKeep={() => {
          show({ open: account.id });
        }}
        onRemoved={() => {
          show();
        }}
      />
    );
  return undefined;
}

/** The page: while the vault lost keys, the checklist that brings them back, unless a sign-in just came back. */
export function ConnectionsPage() {
  const address = useAddress();
  const { data: secrets } = useQuery(secretsQuery);
  const { data: accounts } = useQuery(connectionsQuery);
  const { data: spaces } = useQuery(spacesQuery);
  if (!secrets || !accounts || !spaces) return null;
  const held = { secrets, accounts, spaces };
  const page = accountPage(held, address);
  if (page) return page;
  if (secrets.some(isWaiting) && !address.search.sign_in)
    return <ReconnectPage secrets={secrets} />;
  return <Panes held={held} {...address} />;
}
