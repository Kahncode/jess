// The mail of a connected account (setup-connections.js, Google open), in Settings and in the onboarding. Turned on, Google
// is opened for that permission alone, unless it allows it already; turned off, Jess stops using it at once (D141).

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { mailApi } from "@/guides/google";
import { type Connection, connectionsQuery } from "@/routes/connect/data";
import { lacks, MAIL_PARTS, type MailChoice, type MailPart } from "@/routes/connect/mail-data";
import { MailSection } from "@/routes/connect/mail-section";
import { FIX, WHY } from "@/routes/settings/account-words";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useWrite } from "@/shell/undo-context";

const NOT_ALLOWED = "Google hasn't allowed it yet. Reconnect, and leave its box ticked";

const COULD_SEND = {
  granted: "Off, so I never send, though Google would let me. Sign in again, and it no longer does",
  // Another permission is what lets it: signing in again takes nothing away
  counted: "Off, so I never send, though Google counts it in what you allowed",
};

function useChooseMail(account: Connection, from: string | null) {
  const write = useWrite();
  const queryClient = useQueryClient();
  // Null: a sign-in is what a new permission takes, whatever else is wrong
  const signIn = useReconnect({ connection: account.id, problem: null, from });
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const choose = async (choice: MailChoice, part: MailPart) => {
    if (busy || signIn.busy) return;
    setBusy(true);
    setRefused("");
    try {
      const params = { path: { connection_id: account.id } };
      const { value } = await write((init) =>
        api.PUT("/api/connections/{connection_id}/mail", { params, body: choice, ...init }),
      );
      queryClient.setQueryData(connectionsQuery.queryKey, (all: Connection[] | undefined) =>
        all?.map((each) => (each.id === value.id ? value : each)),
      );
      if (choice[part] && lacks(value, part)) await signIn.reconnect();
    } catch (error) {
      setRefused(
        refusalText(error, { ...REFUSED, not_found: "This account was removed already." }),
      );
    }
    setBusy(false);
  };
  return { choose, refused: refused || signIn.said, signIn };
}

/** Why the mail alone isn't read, and what fixes it. */
function Why({ account: { mail, problem, project } }: { account: Connection }) {
  // What the whole account has is said once, and a permission on its own line
  if (!mail.problem || problem || mail.problem === "permission_missing") return null;
  if (mail.problem !== "api_switched_off")
    return (
      <p className="small">
        {WHY[mail.problem]} {FIX[mail.problem]}
      </p>
    );
  return (
    <p className="small">
      Mail is off in your Google app. Turn on <GmailApi project={project} />, then test again.
      Google can take a few minutes.
    </p>
  );
}

function GmailApi({ project }: { project: string | null }) {
  const { text, href } = mailApi(project);
  return (
    <a className="link" href={href} target="_blank" rel="noreferrer">
      {text}
    </a>
  );
}

/** `about`: which account, where it isn't said around it. `from`: the page to come back to, null for Settings. */
export function AccountMail({
  account,
  about,
  from,
}: {
  account: Connection;
  about?: string;
  from: string | null;
}) {
  const { choose, refused, signIn } = useChooseMail(account, from);
  const { choice, can_send } = account.mail;
  const lacking = MAIL_PARTS.filter((part) => choice[part] && lacks(account, part));
  const couldSend = choice.on && !choice.send && can_send === "yes";
  const sendGranted = account.granted.includes("mail_send");
  return (
    <MailSection
      choice={choice}
      about={about}
      notes={{
        ...Object.fromEntries(lacking.map((part) => [part, NOT_ALLOWED])),
        ...(couldSend && { send: COULD_SEND[sendGranted ? "granted" : "counted"] }),
      }}
      onChange={(next, part) => void choose(next, part)}
    >
      {!choice.on && (
        <p className="small">
          First, turn on <GmailApi project={account.project} /> in your Google app.
        </p>
      )}
      {choice.on && <Why account={account} />}
      {couldSend && sendGranted && (
        <div>
          <Button action="connect" disabled={signIn.busy} onClick={() => void signIn.reconnect()}>
            Sign in again
          </Button>
        </div>
      )}
      {lacking.length > 0 && from !== null && (
        <div>
          <Button action="connect" disabled={signIn.busy} onClick={() => void signIn.reconnect()}>
            Reconnect
          </Button>
        </div>
      )}
      {refused && <Warning>{refused}</Warning>}
    </MailSection>
  );
}
