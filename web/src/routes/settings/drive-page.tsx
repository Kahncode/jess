// What Jess sees in an account's Drive (setup-home-route.js, features §18b, D184), in the place of Connections. Each choice
// is saved at once: less is so from then on, and more once you signed in for it at Google. Back from there, each permission
// is tested.

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Findings } from "@/components/guide";
import { Line, Lines, Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { googleGuide } from "@/guides/google";
import { accountName, type Connection, connectionsQuery } from "@/routes/connect/data";
import {
  allowsMore,
  type DriveChoice,
  driveQuery,
  type DriveSees,
  isWide,
  lacksDrive,
  seeing,
} from "@/routes/connect/drive-data";
import { linesOf, titleOf } from "@/routes/connect/found";
import { Option } from "@/routes/connect/option";
import { driveFound } from "@/routes/connect/use-checks";
import { AccountPage } from "@/routes/settings/account-parts";
import { refusedSignIn } from "@/routes/settings/account-words";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { DriveFolders, type Names } from "@/routes/settings/drive-folders";
import { Section } from "@/routes/settings/section";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useWrite } from "@/shell/undo-context";

const CHOICES: readonly { id: DriveSees; name: string; note?: string }[] = [
  { id: "made", name: "Only files I make" },
  {
    id: "meet",
    name: "Also notes from Google Meet",
    note: "What Gemini writes in meetings you host, wherever it is saved",
  },
  { id: "folders", name: "Also folders you pick", note: "And the notes from Google Meet" },
  { id: "all", name: "All of it" },
];
const FILING = "File things there too";

function useChooseDrive(account: Connection) {
  const write = useWrite();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  /** Whether it was saved. */
  const choose = async (choice: DriveChoice): Promise<boolean> => {
    if (busy) return false;
    setBusy(true);
    setRefused("");
    try {
      const params = { path: { connection_id: account.id } };
      const { value } = await write((init) =>
        api.PUT("/api/connections/{connection_id}/drive", { params, body: choice, ...init }),
      );
      queryClient.setQueryData(connectionsQuery.queryKey, (all: Connection[] | undefined) =>
        all?.map((each) => (each.id === value.id ? value : each)),
      );
      return true;
    } catch (error) {
      setRefused(
        refusalText(error, { ...REFUSED, not_found: "This account was removed already." }),
      );
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { choose, busy, refused };
}

/** What works of the choice, and what is missing with its fix. */
function linesFor(account: Connection, drive: Schemas["DriveTest"]) {
  const { kind, project, mail } = account;
  const guide = googleGuide(kind, { address: "", project, mail: mail.choice.on });
  const found = driveFound({ drive, connection: account });
  return linesOf(guide, { found, jessCalendar: null, sending: null }, account, null);
}

function useDrive(account: Connection) {
  const { data, isError, isPlaceholderData } = useQuery({
    ...driveQuery(account),
    placeholderData: keepPreviousData,
  });
  const current = isPlaceholderData ? undefined : data;
  const answered = data && !data.problem ? data.folders : "waiting";
  const failed = isError || Boolean(current?.problem);
  const names: Names = lacksDrive(account) ? "signIn" : failed ? "failed" : answered;
  return { names, current };
}

export function DrivePage({
  account,
  refused,
  signedIn,
  onBack,
}: {
  account: Connection;
  /** Why the sign-in that just came back failed. */
  refused: string | undefined;
  /** You just signed in for it. */
  signedIn: boolean;
  onBack: () => void;
}) {
  const { drive } = account;
  const saving = useChooseDrive(account);
  const { names, current } = useDrive(account);
  const from = `/settings/connections?open=${encodeURIComponent(account.id)}&drive=true`;
  const signIn = useReconnect({ connection: account.id, problem: null, from });
  const lines = current ? linesFor(account, current) : [];
  const lacking = lacksDrive(account);
  // A permission still to ask for is no failure before you signed in for it
  const shows = lines.length > 0 && (signedIn || (!lacking && lines.some(({ ok }) => !ok)));
  const why = saving.refused || signIn.said || (refused ? refusedSignIn(refused, account) : "");
  return (
    <AccountPage
      title="What I see in Drive"
      sub={`${accountName(account.kind)}. I search Drive where it is and never copy it.`}
      back="Connections"
      onBack={onBack}
    >
      {why && <Warning>{why}</Warning>}
      {shows && (
        <Section title={titleOf(lines)}>
          <Findings found={lines} />
        </Section>
      )}
      <div className="opts" role="group" aria-label="What I see in Drive">
        {CHOICES.map(({ id, name, note }) => (
          <Option
            key={id}
            name={name}
            note={note}
            chosen={id === drive.sees}
            onChoose={() => {
              if (id !== drive.sees) void saving.choose(seeing(drive, id));
            }}
          />
        ))}
      </div>
      {drive.sees === "folders" && (
        <DriveFolders
          folders={drive.folders}
          names={names}
          busy={saving.busy}
          onChange={(folders) => saving.choose({ ...drive, folders })}
        />
      )}
      {isWide(drive.sees) && (
        <Lines>
          <Line
            main={FILING}
            note="Create, move and change files. Deleting and sharing ask each time"
            end={
              <Switch
                label={FILING}
                on={drive.write}
                onChange={(write) => void saving.choose({ ...drive, write })}
              />
            }
          />
        </Lines>
      )}
      {allowsMore(account) && (
        <p className="small">
          Since an earlier sign-in, Google would let me do more in your Drive than you chose here.
          My vault refuses it.
        </p>
      )}
      {(lacking || lines.some(({ again }) => again)) && (
        <div>
          <Button
            action="connect"
            variant="primary"
            disabled={signIn.busy}
            onClick={() => void signIn.reconnect()}
          >
            Sign in at Google
          </Button>
        </div>
      )}
    </AccountPage>
  );
}
