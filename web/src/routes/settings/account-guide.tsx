// An account's Google app, again (setup-0-google.js): shown when Google refuses the client ID or secret Jess has, or
// the vault lost them. The two codes go to the vault through a secure field (tech §6.1), then Google's page opens.

import { useState } from "react";

import { api, send } from "@/api/client";
import { SetupGuide } from "@/components/guide";
import { Warning } from "@/components/surfaces";
import { type GoogleField, googleGuide } from "@/guides/google";
import { leaveFor } from "@/lib/leave";
import { saveValue } from "@/lib/secure-field";
import { AccountPage } from "@/routes/settings/account-parts";
import { labelOf, refusedSignIn } from "@/routes/settings/account-words";
import { type Account, isWaiting, REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";

const NOT_SAVED = {
  ...REFUSED,
  not_found: "This account was removed already.",
  invalid_value: "These aren't the two codes of a Google app. Copy both again from step 1.",
  sign_in_failed: "I saved them, but Google refused to start a sign-in. Check both codes.",
};

function useNewClient(account: Account) {
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const at = { params: { path: { connection_id: account.id } } };
  const run = async (typed: Record<GoogleField, string>, clear: () => void) => {
    setBusy(true);
    setRefused("");
    try {
      const { client_id, client_secret } = typed;
      await saveValue(
        (init) => api.POST("/api/connections/{connection_id}/client/fields", { ...at, ...init }),
        JSON.stringify({ client_id, client_secret }),
      );
      clear();
      const { address } = await send((init) =>
        api.POST("/api/connections/{connection_id}/sign-in", { ...at, ...init }),
      );
      leaveFor(address);
    } catch (error) {
      setRefused(refusalText(error, NOT_SAVED));
    }
    setBusy(false);
  };
  return { busy, refused, run };
}

export function GuidePage({ account, onBack }: { account: Account; onBack: () => void }) {
  const { busy, refused, run } = useNewClient(account);
  const lost = account.secrets.some((each) => each.kind === "oauth_client" && isWaiting(each));
  return (
    <AccountPage
      title={labelOf(account)}
      sub="About 5 minutes. If you still have its app, start at step 2."
      back="Connections"
      onBack={onBack}
    >
      {!lost && <Warning>{refusedSignIn("client_refused", account)}</Warning>}
      <SetupGuide
        guide={googleGuide(account.kind, location.origin)}
        busy={busy}
        onTest={(typed, clear) => void run(typed, clear)}
      />
      {refused && <Warning>{refused}</Warning>}
    </AccountPage>
  );
}
