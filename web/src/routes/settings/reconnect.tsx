// Settings, Connections after a restore whose vault couldn't be opened (setup-reconnect.js; tech §2.8, level 4): one line
// per key it lost, what it was for and how to get it again, each ticked off by a test call. An account's sign-in comes
// with the first one (M4): until then no such line has a button.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { SecretInput } from "@/components/field";
import { Dot, Line, Lines, Warning } from "@/components/surfaces";
import { saveValue } from "@/lib/secure-field";
import { BUCKET_SETUP } from "@/routes/settings/backups-data";
import {
  isWaiting,
  REFUSED,
  type Secret,
  secretsQuery,
  vaultQuery,
} from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { KIT_COMMAND } from "@/routes/settings/recovery-kit";
import { Section } from "@/routes/settings/section";
import { useSay } from "@/shell/undo-context";

const NEW_VAULT_COMMAND = "sudo jess new-vault";

// The value is saved by then: what is refused is the test call
const NOT_BACK = {
  key_refused: "I saved it, but its service refused it, so it isn't back yet. Enter it again.",
  no_answer:
    "I saved it, but its service didn't answer, so it isn't back yet. Enter it again later.",
  no_test: "I saved it, but I have no way to test it yet, so what needs it still waits.",
};

/** Save the key's new value, then try it. Whether it is back; if not, `refused` says why. */
function useBringBack(secret: Secret) {
  const say = useSay();
  const query = useQuery(secretsQuery);
  const [refused, setRefused] = useState("");
  const bringBack = async (value: string) => {
    const at = { params: { path: { secret_id: secret.id } } };
    setRefused("");
    try {
      await saveValue(
        (init) => api.POST("/api/secrets/{secret_id}/fields", { ...at, body: {}, ...init }),
        value,
      );
      await send((init) => api.POST("/api/secrets/{secret_id}/try", { ...at, ...init }));
      say(`${secret.name} works again`);
    } catch (error) {
      setRefused(refusalText(error, { ...REFUSED, ...NOT_BACK }));
    }
    void query.refetch();
  };
  return { refused, bringBack };
}

/** Nothing can be saved in a vault that can't be opened: starting another is yours to choose, on the server. */
function StartAgain() {
  return (
    <div className="grid gap-2 pb-3">
      <p className="small muted">
        My old vault is still there, closed, so I have nowhere to keep this key. If you have its
        recovery kit, put its key back on your server. To start again without it, run there
      </p>
      <Command>{NEW_VAULT_COMMAND}</Command>
    </div>
  );
}

function ToBringBack({ secret }: { secret: Secret }) {
  const router = useRouter();
  const [entering, setEntering] = useState(false);
  const { data: vault } = useQuery(vaultQuery);
  const { refused, bringBack } = useBringBack(secret);
  const signsIn = secret.kind === "oauth_token";
  // A bucket is tested before it is saved: its setup takes the key, and brings it back
  const isBucket = secret.kind === "bucket_key";
  const enter = () => {
    if (isBucket && vault?.state !== "cannot_open") void router.navigate({ href: BUCKET_SETUP });
    else setEntering(!entering);
  };
  return (
    <>
      <Line
        main={secret.name}
        note={`${secret.purpose}. ${secret.get_again}`}
        wrap
        end={
          !signsIn && (
            <Button
              action="connect"
              aria-expanded={entering}
              aria-label={`Enter the key: ${secret.name}`}
              onClick={enter}
            >
              Enter the key
            </Button>
          )
        }
      />
      {entering && vault?.state === "cannot_open" && <StartAgain />}
      {entering && !isBucket && vault && vault.state !== "cannot_open" && (
        <div className="pb-3">
          <SecretInput
            label={`New ${secret.name}`}
            hint="Goes straight to your vault. I never see it. Then I try it once."
            onSave={bringBack}
            onClose={() => {
              setEntering(false);
            }}
          />
        </div>
      )}
      {entering && refused && <Warning>{refused}</Warning>}
    </>
  );
}

function Back({ secret }: { secret: Secret }) {
  return (
    <Line
      main={
        <span className="flex items-center gap-2">
          <Dot status="done" />
          <span>
            {secret.name}
            <br />
            <span className="small muted">{secret.purpose}. Working again</span>
          </span>
        </span>
      }
    />
  );
}

/** The new kit, with the new vault's key and, once it is back, the bucket's. */
function SaveKit({ withBucket }: { withBucket: boolean }) {
  return (
    <div className="grid gap-2">
      <p className="small muted">
        {withBucket ? "After the bucket key, save" : "Then save"} your new recovery kit. On your
        server, run
      </p>
      <Command>{KIT_COMMAND}</Command>
    </div>
  );
}

export function ReconnectPage({ secrets }: { secrets: Secret[] }) {
  const lost = secrets.filter((secret) => secret.missing_since !== null);
  const waiting = lost.filter(isWaiting);
  const back = lost.filter((secret) => !isWaiting(secret));
  return (
    <div className="page reconnect">
      <div>
        <h2>Bring back your keys</h2>
        <p className="muted">
          I was restored without the key to my vault, so I can&apos;t open what it held. Everything
          else is here. What needs a missing key waits until it is back.
        </p>
      </div>
      <Section title={`${String(waiting.length)} to bring back`}>
        <Lines>
          {waiting.map((secret) => (
            <ToBringBack key={secret.id} secret={secret} />
          ))}
        </Lines>
      </Section>
      {back.length > 0 && (
        <Section title="Done">
          <Lines>
            {back.map((secret) => (
              <Back key={secret.id} secret={secret} />
            ))}
          </Lines>
        </Section>
      )}
      <SaveKit withBucket={lost.some((secret) => secret.kind === "bucket_key")} />
    </div>
  );
}
