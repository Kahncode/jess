// Before an account leaves Jess (setup-0-google.js, Remove Google; tech §5.1): what goes, what stays, and only then
// Remove it. Nothing brings it back but connecting it again, so its line has no Undo.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import { useAssistant } from "@/lib/theme";
import { accountName, type Connection, useForSpace } from "@/routes/connect/data";
import { AccountPage } from "@/routes/settings/account-parts";
import { addressOf } from "@/routes/settings/account-words";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { Section } from "@/routes/settings/section";
import { useSay } from "@/shell/undo-context";

function useRemove(account: Connection, onRemoved: () => void) {
  const say = useSay();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const remove = async () => {
    if (busy) return;
    setBusy(true);
    setRefused("");
    try {
      const { value } = await send((init) =>
        api.DELETE("/api/connections/{connection_id}", {
          params: { path: { connection_id: account.id } },
          ...init,
        }),
      );
      const asks = value.asks_where
        ? `. Your Inbox asks where the new ${JESS_CALENDAR} calendar goes`
        : "";
      say(`Removed ${accountName(account.kind)}${asks}`);
      onRemoved();
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
      setBusy(false);
    }
    await queryClient.invalidateQueries({ queryKey: ["connections"] });
    await queryClient.invalidateQueries({ queryKey: ["secrets"] });
  };
  return { busy, refused, remove };
}

function WhatHappens({ account }: { account: Connection }) {
  const { name } = useAssistant();
  return (
    <Section title="What happens">
      <Lines>
        <Line
          main={`Its events leave ${name}`}
          note="They stay in Google. I stop planning around them"
        />
        {account.calendars.some((calendar) => calendar.jess) && (
          <Line
            main={`The ${JESS_CALENDAR} calendar stays in Google`}
            note="I find it again if you connect this account later. Until then, I ask where to make a new one"
          />
        )}
        <Line
          main="I forget the sign-in and the two codes"
          note="Connecting again takes about 5 minutes"
        />
        <Line
          main="Your tasks stay"
          note="With the times they have now, and their links to events"
        />
      </Lines>
    </Section>
  );
}

export function RemovePage({
  account,
  onKeep,
  onRemoved,
}: {
  account: Connection;
  onKeep: () => void;
  onRemoved: () => void;
}) {
  const { busy, refused, remove } = useRemove(account, onRemoved);
  const address = addressOf(account);
  const about = useForSpace(account.space_id);
  return (
    <AccountPage
      title={`Remove ${accountName(account.kind)}?`}
      sub={[address && `${address}.`, about].filter(Boolean).join(" ")}
      back="Connections"
      onBack={onKeep}
    >
      <WhatHappens account={account} />
      {refused && <Warning>{refused}</Warning>}
      <div className="flex flex-wrap items-center gap-2">
        <Button action="delete" variant="final" disabled={busy} onClick={() => void remove()}>
          Remove it
        </Button>
        <Button action="close" onClick={onKeep}>
          Keep it
        </Button>
      </div>
    </AccountPage>
  );
}
