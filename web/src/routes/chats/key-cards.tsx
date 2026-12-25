// Keys pasted in a chat (features §18b, D96). A known one was taken out before Jess kept or read anything, and goes to
// the vault through a secure field; what only looks random wasn't sent yet.

import { type SubmitEvent, useState } from "react";

import { api, ApiError, type Schemas, send } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Card, Warning } from "@/components/surfaces";
import { saveValue } from "@/lib/secure-field";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { type CaughtKey, type HeldBack, useChats } from "@/shell/chats-context";
import { useSay } from "@/shell/undo-context";

/** What the vault keeps of it. It may be sent nowhere until something that needs it says where. */
function detailsOf(key: CaughtKey, name: string, purpose: string): Schemas["SecretDetails"] {
  return {
    name,
    purpose,
    kind: "api_key",
    connection: "chat",
    standalone: true,
    scopes: [],
    allowed_hosts: [],
    get_again: `${key.name}, where you made it`,
  };
}

const MODELS = "OpenRouter";

/** Save it. Returns what to say of it. */
async function save(key: CaughtKey, name: string, purpose: string): Promise<string> {
  if (key.name !== MODELS) {
    const body = detailsOf(key, name, purpose);
    await saveValue((init) => api.POST("/api/secrets/fields", { body, ...init }), key.value);
    return "Saved to your vault";
  }
  // The one key Jess has a place for already: once tried, it is the one its models use
  await saveValue((init) => api.POST("/api/models/key/fields", init), key.value);
  return send((init) => api.POST("/api/models/key/test", init)).then(
    () => "Saved to your vault. It works",
    (error: unknown) =>
      error instanceof ApiError && error.code === "key_refused"
        ? "Saved to your vault, but OpenRouter refused it"
        : "Saved to your vault. I couldn't try it yet",
  );
}

function SaveForm({ caught, onClose }: { caught: CaughtKey; onClose: () => void }) {
  const { forgetKey } = useChats();
  const say = useSay();
  const [name, setName] = useState(`${caught.name} key`);
  const [purpose, setPurpose] = useState("");
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    void save(caught, name.trim(), purpose.trim())
      .then((said) => {
        forgetKey(caught.id);
        say(said);
      })
      .catch((error: unknown) => {
        setRefused(refusalText(error, REFUSED));
        setBusy(false);
      });
  };
  return (
    <form className="grid gap-3" aria-label="Save the key" onSubmit={submit}>
      {caught.name === MODELS ? (
        <p className="small muted">It replaces the OpenRouter key there is, for my models.</p>
      ) : (
        <>
          <Field
            label="Name"
            value={name}
            required
            maxLength={80}
            onChange={(event) => {
              setName(event.target.value);
            }}
          />
          <Field
            label="What it is for"
            value={purpose}
            required
            maxLength={200}
            autoFocus
            onChange={(event) => {
              setPurpose(event.target.value);
            }}
          />
        </>
      )}
      <p className="small muted">The key goes straight to your vault. No model sees it.</p>
      {refused && <Warning>{refused}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" type="submit" disabled={busy}>
          Save
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}

export function CaughtCard({ caught }: { caught: CaughtKey }) {
  const { forgetKey } = useChats();
  const [saving, setSaving] = useState(false);
  return (
    <Card label="That looks like a key">
      <div>
        <h3>That looks like a key</h3>
        <p className="muted">I removed it before any model saw it.</p>
      </div>
      {saving ? (
        <SaveForm
          caught={caught}
          onClose={() => {
            setSaving(false);
          }}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button
            action="confirm"
            onClick={() => {
              setSaving(true);
            }}
          >
            Save the key to the vault
          </Button>
          <Button
            action="close"
            onClick={() => {
              forgetKey(caught.id);
            }}
          >
            Discard the key
          </Button>
        </div>
      )}
    </Card>
  );
}

/** What may be a key: it goes as it is, or back to its field. */
export function HeldCard({
  held,
  onSend,
  onEdit,
}: {
  held: HeldBack;
  onSend: () => void;
  onEdit: () => void;
}) {
  return (
    <>
      <div className="me" data-from="you">
        {held.text}
      </div>
      <Card label="Is this a key?">
        <div>
          <h3>Is this a key?</h3>
          <p className="muted">It looks random. I have not sent it yet.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button action="send" onClick={onSend}>
            Send anyway
          </Button>
          <Button action="edit" onClick={onEdit}>
            Edit the message
          </Button>
        </div>
      </Card>
    </>
  );
}
