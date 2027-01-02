// The guide to connect a Google account (setup-0-google.js), in Settings and in the onboarding: whose account it is, the
// four things to do at Google with what I may do in the mail, then the sign-in there. Coming back to it shows what is saved already.

import { type ReactNode, useState } from "react";

import { SecretField } from "@/components/field";
import { Segmented } from "@/components/segmented";
import { LinkButton } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { type GoogleGuide, type GoogleKind, googleGuide, projectOf } from "@/guides/google";
import type { Found } from "@/routes/chats/guide-found";
import { HelpedGuide } from "@/routes/chats/guide-help";
import {
  chosenAmong,
  type Connection,
  isConnected,
  type SpaceChoice,
  spaceFor,
} from "@/routes/connect/data";
import { KindChoice } from "@/routes/connect/kind-choice";
import type { MailChoice } from "@/routes/connect/mail-data";
import { MailSection } from "@/routes/connect/mail-section";
import { useConnect } from "@/routes/connect/use-connect";
import { inSentence } from "@/routes/settings/device-names";
import { useFormat } from "@/shell/format";

// Suggested for a new account: reading, drafts and automatic replies. Sending and archiving are each
// turned on by you (D141)
const AT_FIRST: MailChoice = { on: true, send: false, organize: false, auto_reply: true };
const CALLBACK = "/oauth/google/callback";

export interface ConnectGuideProps {
  /** The one being connected, null before it is added. */
  connection: Connection | null;
  spaces: readonly SpaceChoice[];
  /** Why the last sign-in failed. */
  warning: string;
  /** Google refused the codes saved: ask for both again. */
  codesRefused: boolean;
  /** Ask for the space whatever the kind says of it. */
  askSpace?: boolean;
  /** The page to come back to from Google, null for Settings. */
  from: string | null;
  onAdded: (id: string) => void;
  /** Show what to send an admin. */
  onBlocked: (id: string) => void;
  /** The page's end, with the button that signs in. */
  children: (busy: boolean) => ReactNode;
}

/**
 * What was chosen: the account's kind, and its space, which follows the kind until you choose another. `asks`: the space
 * is shown, as it is wherever the kind alone doesn't say it.
 */
function useChosen({ connection, spaces, askSpace = false }: ConnectGuideProps) {
  const [kind, setKind] = useState<GoogleKind>(connection?.kind ?? "personal");
  const [choice, setChoice] = useState(() => {
    const kept = spaces.find(({ id }) => id === connection?.space_id);
    return kept === spaceFor(kind, spaces) ? undefined : kept;
  });
  const picked = choice && chosenAmong(spaces, choice);
  const guessed = spaceFor(kind, spaces);
  return {
    kind,
    setKind,
    space: picked ?? guessed ?? spaces[0],
    setSpace: setChoice,
    asks: askSpace || picked !== undefined || !guessed,
  };
}

/** Whose account it is: its space, when it is asked, and its kind. */
function Whose({
  spaces,
  chosen,
}: {
  spaces: readonly SpaceChoice[];
  chosen: ReturnType<typeof useChosen>;
}) {
  const { kind, setKind, space, setSpace, asks } = chosen;
  return (
    <>
      {asks && space && (
        <section className="sec">
          <span className="label">Space</span>
          <div>
            <Segmented
              label="Space"
              segments={spaces.map(({ name }) => ({ id: name, label: name }))}
              value={space.name}
              onChange={(name) => {
                setSpace(spaces.find((each) => each.name === name));
              }}
            />
          </div>
        </section>
      )}
      <KindChoice kind={kind} onChange={setKind} />
    </>
  );
}

/** The codes: saved already, for this kind of account and this app, or to type. */
function useCodes({ connection, codesRefused }: ConnectGuideProps, kind: GoogleKind) {
  const known = connection?.client_id ?? null;
  const [clientId, setClientId] = useState(known ?? "");
  const [replacing, setReplacing] = useState(codesRefused);
  const secret = connection?.secrets.find((each) => each.kind === "oauth_client");
  const held = secret && (!secret.missing_since || secret.back_at) ? secret : undefined;
  const same = connection?.kind === kind && (known === null || clientId.trim() === known);
  const saved = held && same && !replacing ? held : undefined;
  return {
    known,
    clientId,
    setClientId,
    saved,
    replace: () => {
      setReplacing(true);
    },
    keep: () => {
      setReplacing(false);
    },
  };
}

function SavedSecret({ at, onReplace }: { at: string; onReplace: () => void }) {
  const format = useFormat();
  return (
    <SecretField
      label="Client secret"
      saved={inSentence(format.ago(at))}
      hint="In your vault. I never see it."
      onReplace={onReplace}
    />
  );
}

/** What stands in place of the codes' fields once they are saved. */
function savedFields({ saved, known, replace }: ReturnType<typeof useCodes>) {
  if (!saved) return {};
  return {
    ...(known === null && { clientId: null }),
    clientSecret: <SavedSecret at={saved.saved_at} onReplace={replace} />,
  };
}

/** Google shows some refusals on its own page and never sends you back: what they mean. */
function StoppedAtGoogle({ onBlocked }: { onBlocked: () => void }) {
  return (
    <p className="small">
      Did Google stop you with an error? If your organization blocks the app,{" "}
      <LinkButton onClick={onBlocked}>here is what to send your admin</LinkButton>. If it names the
      client or the redirect, check the address of step 1 and the two codes of step 2.
    </p>
  );
}

/** What stopped the sign-in, and the step to take again: the codes', or the sign-in's, the last. */
function stoppedBy(
  { warning, codesRefused }: ConnectGuideProps,
  refused: string,
  guide: GoogleGuide,
): Found | null {
  if (refused) return { words: refused, step: null };
  if (!warning) return null;
  const step = codesRefused ? guide.test.problems.app_refused.step : guide.steps.length;
  return { words: warning, step };
}

export function ConnectGuide(props: ConnectGuideProps) {
  const { connection, spaces, warning, from, onAdded, onBlocked, children } = props;
  const chosen = useChosen(props);
  const { kind, space } = chosen;
  const codes = useCodes(props, kind);
  const [mail, setMail] = useState(connection?.mail.choice ?? AT_FIRST);
  const { busy, refused, connect } = useConnect(from, onAdded);
  const fixed = connection !== null && (isConnected(connection) || connection.granted.length > 0);
  const guide = googleGuide(kind, {
    address: `${location.origin}${CALLBACK}`,
    project: projectOf(codes.clientId),
    mail: mail.on,
  });
  const signIn = (typed: { clientId: string; clientSecret: string }, clear: () => void) => {
    if (!space) return;
    void connect(connection, { kind, space, codes: codes.saved ? null : typed, mail }, () => {
      clear();
      codes.keep();
    });
  };
  const stopped = connection && !isConnected(connection) && codes.known !== null && (
    <StoppedAtGoogle
      onBlocked={() => {
        onBlocked(connection.id);
      }}
    />
  );
  return (
    <>
      {(refused || warning) && <Warning>{refused || warning}</Warning>}
      {!fixed && <Whose spaces={spaces} chosen={chosen} />}
      <HelpedGuide
        guide={guide}
        stopped={stoppedBy(props, refused, guide)}
        values={{ clientId: codes.clientId }}
        saved={savedFields(codes)}
        after={{ 3: <MailSection choice={mail} onChange={setMail} /> }}
        onTyped={(field, value) => {
          if (field === "clientId") codes.setClientId(value);
        }}
        busy={busy}
        onTest={signIn}
        end={
          <>
            {stopped}
            {children(busy)}
          </>
        }
      />
    </>
  );
}
