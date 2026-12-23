// Settings, Connections (setup-connections.js): for now, the keys and logins that belong to no connection, each with
// what it is for, when it was used and where it may go, Replace and Delete. Its value is never shown. The accounts by
// space come with M4.

import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { SecretInput } from "@/components/field";
import { Icon } from "@/components/icon";
import { saveValue } from "@/lib/secure-field";
import { factsOf, type Secret, secretsQuery } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { Said } from "@/routes/settings/parts";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";

const REFUSED = {
  not_found: "It was deleted already.",
  invalid_value: "I can't save that: it is empty, too long or not text.",
  secrets_unavailable: "My vault doesn't answer, so nothing changed. Try again.",
  vault_cannot_open: "I can't open my vault, so nothing changed.",
  updating: "I'm updating, back shortly. Nothing changed.",
};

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

function SecretPane({
  secret,
  replacing,
  onReplacing,
}: {
  secret: Secret;
  replacing: boolean;
  onReplacing: (replacing: boolean) => void;
}) {
  const format = useFormat();
  const [deleting, setDeleting] = useState(false);
  const close = () => {
    onReplacing(false);
  };
  const writes = useSecretWrites(secret, close);
  return (
    <section aria-label={secret.name}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>{secret.name}</h2>
          <p className="muted">{secret.purpose}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            action="connect"
            aria-expanded={replacing}
            onClick={() => {
              onReplacing(true);
            }}
          >
            Replace
          </Button>
          <Button
            action="delete"
            variant="delete"
            onClick={() => {
              setDeleting(true);
            }}
          >
            Delete
          </Button>
        </div>
      </div>
      {replacing && (
        <SecretInput
          label={`New ${secret.name}`}
          hint={`Goes straight to your vault. I never see it. To get a new one: ${secret.get_again}`}
          onSave={writes.replace}
          onClose={close}
        />
      )}
      {writes.refused && <Said text={writes.refused} />}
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
      <ConfirmDialog
        open={deleting}
        title={`Delete ${secret.name}?`}
        text={`What needs it stops working until you save another. To get it again: ${secret.get_again}`}
        confirm="Delete"
        keep="Keep it"
        onConfirm={() => {
          setDeleting(false);
          void writes.remove();
        }}
        onClose={() => {
          setDeleting(false);
        }}
      />
    </section>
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

export function ConnectionsPage() {
  const search: { open?: string; replace?: boolean } = useSearch({ strict: false });
  const navigate = useNavigate();
  const { data } = useQuery(secretsQuery);
  if (!data) return null;
  const secrets = data.filter((secret) => secret.standalone);
  const chosen = secrets.find((secret) => secret.id === search.open);
  // On a computer one is always open: the first, until another is chosen
  const open = chosen ?? secrets[0];
  const show = (id?: string, replace = false) => {
    void navigate({
      to: "/settings/$page",
      params: { page: "connections" },
      search: { ...(id && { open: id }), ...(replace && { replace }) },
      replace: id === search.open,
    });
  };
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
            replacing={open === chosen && search.replace === true}
            onReplacing={(replacing) => {
              show(open.id, replacing);
            }}
          />
        )}
      </div>
    </div>
  );
}
