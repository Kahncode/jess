// Settings, Connections (setup-connections.js): for now, the keys and logins that belong to no connection, each with
// what it is for, when it was used and where it may go, Replace and Delete. Its value is never shown. The accounts by
// space come with M4. After a restore without the vault, the reconnect checklist takes its place (reconnect.tsx).

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useRouter, useSearch } from "@tanstack/react-router";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { SecretInput } from "@/components/field";
import { Icon } from "@/components/icon";
import { saveValue } from "@/lib/secure-field";
import { BUCKET_SETUP } from "@/routes/settings/backups-data";
import {
  factsOf,
  isWaiting,
  REFUSED,
  type Secret,
  secretsQuery,
} from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { Said } from "@/routes/settings/parts";
import { ReconnectPage } from "@/routes/settings/reconnect";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";

function useSecretWrites(secret: Secret, onDone: () => void) {
  const say = useSay();
  const query = useQuery(secretsQuery);
  const [refused, setRefused] = useState("");
  const run = async (call: () => Promise<unknown>, done: string) => {
    setRefused("");
    try {
      await call();
      say(done);
      onDone();
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
    // Refused or not: the vault may have it though its answer was lost
    void query.refetch();
  };
  const at = { params: { path: { secret_id: secret.id } } };
  return {
    refused,
    replace: (value: string) =>
      run(
        () =>
          saveValue(
            (init) => api.POST("/api/secrets/{secret_id}/fields", { ...at, body: {}, ...init }),
            value,
          ),
        `Saved the new ${secret.name}`,
      ),
    remove: () =>
      run(
        () => send((init) => api.DELETE("/api/secrets/{secret_id}", { ...at, ...init })),
        `Deleted ${secret.name}`,
      ),
  };
}

function SecretHead({
  secret,
  replacing,
  onReplace,
  onDelete,
}: {
  secret: Secret;
  replacing: boolean;
  onReplace: () => void;
  onDelete: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2>{secret.name}</h2>
        <p className="muted">{secret.purpose}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button action="connect" aria-expanded={replacing} onClick={onReplace}>
          Replace
        </Button>
        <Button action="delete" variant="delete" onClick={onDelete}>
          Delete
        </Button>
      </div>
    </div>
  );
}

function SecretFacts({ secret }: { secret: Secret }) {
  const format = useFormat();
  return (
    <>
      <dl className="facts">
        {factsOf(format, secret).map(([term, value]) => (
          <div className="contents" key={term}>
            <dt>{term}</dt>
            <dd className="num">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="small muted read">
        Kept in your vault. It gets used for you, but the model never sees it, and no screen shows
        it again.
      </p>
    </>
  );
}

function SecretPane({
  secret,
  replacing,
  onReplacing,
}: {
  secret: Secret;
  replacing: boolean;
  onReplacing: (replacing: boolean) => void;
}) {
  const router = useRouter();
  const [deleting, setDeleting] = useState(false);
  // A bucket is tested before it is saved: its setup takes the new key
  const isBucket = secret.kind === "bucket_key";
  const close = () => {
    onReplacing(false);
  };
  const writes = useSecretWrites(secret, close);
  const askToDelete = (asking: boolean) => () => {
    setDeleting(asking);
  };
  return (
    <section aria-label={secret.name}>
      <SecretHead
        secret={secret}
        replacing={replacing && !isBucket}
        onReplace={() => {
          if (isBucket) void router.navigate({ href: BUCKET_SETUP });
          else onReplacing(true);
        }}
        onDelete={askToDelete(true)}
      />
      {replacing && !isBucket && (
        <SecretInput
          label={`New ${secret.name}`}
          hint={`Goes straight to your vault. I never see it. To get a new one: ${secret.get_again}`}
          onSave={writes.replace}
          onClose={close}
        />
      )}
      {writes.refused && <Said text={writes.refused} />}
      <SecretFacts secret={secret} />
      <DeleteDialog
        secret={secret}
        open={deleting}
        onDelete={() => void writes.remove()}
        onClose={askToDelete(false)}
      />
    </section>
  );
}

function DeleteDialog({
  secret,
  open,
  onDelete,
  onClose,
}: {
  secret: Secret;
  open: boolean;
  onDelete: () => void;
  onClose: () => void;
}) {
  return (
    <ConfirmDialog
      open={open}
      title={`Delete ${secret.name}?`}
      text={`What needs it stops working until you save another. To get it again: ${secret.get_again}`}
      confirm="Delete"
      keep="Keep it"
      onConfirm={() => {
        onClose();
        onDelete();
      }}
      onClose={onClose}
    />
  );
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

/** The page's address: the secret open in it, whether its new value is being typed, and how to change both. */
function useAddress() {
  const search: { open?: string; replace?: boolean } = useSearch({ strict: false });
  const navigate = useNavigate();
  const show = (id?: string, replace = false) => {
    void navigate({
      to: "/settings/$page",
      params: { page: "connections" },
      search: { ...(id && { open: id }), ...(replace && { replace }) },
      replace: id === search.open,
    });
  };
  return { opened: search.open, replacing: search.replace === true, show };
}

/** The page: while the vault lost keys, the checklist that brings them back. */
export function ConnectionsPage() {
  const { data } = useQuery(secretsQuery);
  if (!data) return null;
  return data.some(isWaiting) ? <ReconnectPage secrets={data} /> : <SecretsPage data={data} />;
}

function SecretsPage({ data }: { data: Secret[] }) {
  const { opened, replacing, show } = useAddress();
  const secrets = data.filter((secret) => secret.standalone);
  // Any secret, not only a listed one: "Reconnect" on a card opens a connection's
  const chosen = data.find((secret) => secret.id === opened);
  // On a computer one is always open: the first, until another is chosen. Never in place of one to be replaced
  const open = chosen ?? (replacing ? undefined : secrets[0]);
  return (
    <div className="panes" data-open={chosen ? "entry" : "list"}>
      <div className="pane-list">
        <SecretList
          secrets={secrets}
          open={open}
          onOpen={(secret) => {
            show(secret.id);
          }}
        />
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
        {open && (
          <SecretPane
            key={open.id}
            secret={open}
            replacing={open === chosen && replacing}
            onReplacing={(typing) => {
              show(open.id, typing);
            }}
          />
        )}
      </div>
    </div>
  );
}
