// The guide to connect a Google account (setup-0-google.js), in Settings and in the onboarding: whose account it is, the
// four things to do at Google, then the sign-in there. Coming back to it shows what is saved already.

import { type ReactNode, useState } from "react";

import { SecretField } from "@/components/field";
import { SetupGuide } from "@/components/guide";
import { Segmented } from "@/components/segmented";
import { LinkButton } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { type GoogleKind, googleGuide, projectOf } from "@/guides/google";
import { type Connection, isConnected, type SpaceChoice, spaceFor } from "@/routes/connect/data";
import { KindChoice } from "@/routes/connect/kind-choice";
import { useConnect } from "@/routes/connect/use-connect";
import { inSentence } from "@/routes/settings/device-names";
import { useFormat } from "@/shell/format";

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

/** What was chosen: the account's kind, and its space, which follows the kind until you choose one. */
function useChosen({ connection, spaces }: ConnectGuideProps) {
  const [kind, setKind] = useState<GoogleKind>(connection?.kind ?? "personal");
  const [picked, setPicked] = useState(spaces.find(({ id }) => id === connection?.space_id));
  const guessed = spaceFor(kind, spaces);
  return { kind, setKind, space: picked ?? guessed ?? spaces[0], setPicked, guessed };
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

export function ConnectGuide(props: ConnectGuideProps) {
  const {
    connection,
    spaces,
    warning,
    askSpace = false,
    from,
    onAdded,
    onBlocked,
    children,
  } = props;
  const { kind, setKind, space, setPicked, guessed } = useChosen(props);
  const codes = useCodes(props, kind);
  const { busy, refused, connect } = useConnect(from, onAdded);
  const fixed = connection !== null && (isConnected(connection) || connection.granted.length > 0);
  const guide = googleGuide(kind, {
    address: `${location.origin}${CALLBACK}`,
    project: projectOf(codes.clientId),
  });
  const saved = codes.saved && {
    ...(codes.known === null && { clientId: null }),
    clientSecret: <SavedSecret at={codes.saved.saved_at} onReplace={codes.replace} />,
  };
  return (
    <>
      {(refused || warning) && <Warning>{refused || warning}</Warning>}
      {!fixed && (askSpace || !guessed) && space && (
        <section className="sec">
          <span className="label">Space</span>
          <div>
            <Segmented
              label="Space"
              segments={spaces.map(({ name }) => ({ id: name, label: name }))}
              value={space.name}
              onChange={(name) => {
                setPicked(spaces.find((each) => each.name === name));
              }}
            />
          </div>
        </section>
      )}
      {!fixed && <KindChoice kind={kind} onChange={setKind} />}
      <SetupGuide
        guide={guide}
        values={{ clientId: codes.clientId }}
        saved={saved ?? {}}
        onTyped={(field, value) => {
          if (field === "clientId") codes.setClientId(value);
        }}
        busy={busy}
        onTest={({ clientId, clientSecret }, clear) => {
          if (!space) return;
          const typed = codes.saved ? null : { clientId, clientSecret };
          void connect(connection, { kind, space, codes: typed }, () => {
            clear();
            codes.keep();
          });
        }}
        end={
          <>
            {connection && !isConnected(connection) && codes.known !== null && (
              <StoppedAtGoogle
                onBlocked={() => {
                  onBlocked(connection.id);
                }}
              />
            )}
            {children(busy)}
          </>
        }
      />
    </>
  );
}
