// A key or a login of no connection, open in Connections (setup-connections.js; tech §6.1): what it is for, when it was
// used and where it may go, Replace and Delete. Its value is never shown.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { SecretInput } from "@/components/field";
import { saveValue } from "@/lib/secure-field";
import {
  factsOf,
  REFUSED,
  type Secret,
  secretsQuery,
  setupOf,
} from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { Said } from "@/routes/settings/parts";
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

export function SecretPane({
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
  const setup = setupOf(secret);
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
        replacing={replacing && !setup}
        onReplace={() => {
          if (setup) void router.navigate({ href: setup });
          else onReplacing(true);
        }}
        onDelete={askToDelete(true)}
      />
      {replacing && !setup && (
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
