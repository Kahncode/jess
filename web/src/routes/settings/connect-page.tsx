// Settings, Connections, Connect Google and what follows (setup-0-google.js): the guide, then what works, what is missing,
// or what to send your admin.

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Blocked } from "@/routes/connect/blocked";
import {
  accountName,
  type Connecting,
  type Connection,
  isConnected,
  spaceChoices,
  useForSpace,
} from "@/routes/connect/data";
import { ConnectGuide } from "@/routes/connect/guide";
import type { ConnectSearch } from "@/routes/connect/search";
import { AccountTest } from "@/routes/connect/test";
import { useConnect } from "@/routes/connect/use-connect";
import { spacesQuery } from "@/shell/queries";

type Show = (search?: ConnectSearch) => void;

/** A page that takes the place of Connections, or of another settings page, with the way back. */
export function PageFrame({
  title,
  about,
  back = "Connections",
  onBack,
  children,
}: {
  title: string;
  about: string;
  /** The page it takes the place of. */
  back?: string;
  onBack: () => void;
  children: ReactNode;
}) {
  return (
    <div className="page confirm">
      <button type="button" className="link back" onClick={onBack}>
        <Icon name="left" />
        {back}
      </button>
      <div>
        <h2>{title}</h2>
        <p className="muted">{about}</p>
      </div>
      {children}
    </div>
  );
}

function BlockedPage({ connection, onBack }: { connection: Connection; onBack: () => void }) {
  const { busy, refused, signIn } = useConnect(null);
  const state = isConnected(connection) ? "" : "Not connected yet.";
  const about = `${useForSpace(connection.space_id)} ${state}`.trim();
  return (
    <PageFrame title={accountName(connection.kind)} about={about} onBack={onBack}>
      <Blocked connection={connection} refused={refused} />
      <div>
        <Button
          action="connect"
          variant="primary"
          aria-disabled={busy ? true : undefined}
          onClick={() => void signIn(connection.id)}
        >
          Try again
        </Button>
      </div>
    </PageFrame>
  );
}

function TestPage({
  connecting: { connection, warning, justNow },
  onShow,
}: {
  connecting: Extract<Connecting, { view: "test" }>;
  onShow: Show;
}) {
  const space = useForSpace(connection.space_id);
  const connected = isConnected(connection) && connection.problem === null;
  const state = connected ? (justNow ? "Connected just now." : "") : "Not working yet.";
  return (
    <PageFrame
      title={accountName(connection.kind)}
      about={`${space} ${state}`.trim()}
      onBack={() => {
        onShow();
      }}
    >
      <AccountTest key={connection.id} connection={connection} warning={warning} from={null}>
        {(works, body, again) => (
          <>
            {body}
            {works !== null && (
              <div>
                {works ? (
                  <Button
                    action="confirm"
                    variant="primary"
                    onClick={() => {
                      onShow({ open: connection.id });
                    }}
                  >
                    Done
                  </Button>
                ) : (
                  again
                )}
              </div>
            )}
          </>
        )}
      </AccountTest>
    </PageFrame>
  );
}

export function ConnectPage({ connecting, onShow }: { connecting: Connecting; onShow: Show }) {
  const { data: spaces } = useQuery(spacesQuery);
  const back = () => {
    onShow();
  };
  if (!spaces) return null;
  if (connecting.view === "blocked")
    return <BlockedPage connection={connecting.connection} onBack={back} />;
  if (connecting.view === "test") return <TestPage connecting={connecting} onShow={onShow} />;
  // One that worked before: Google refuses its app, or the vault lost its codes
  const { connection } = connecting;
  const again = connection && isConnected(connection) ? connection : null;
  return (
    <PageFrame
      title={again ? accountName(again.kind) : "Connect a Google account"}
      about={
        again
          ? "About 5 minutes. If you still have its app, start at step 2."
          : "About 5 minutes, once for each account."
      }
      onBack={back}
    >
      <ConnectGuide
        {...connecting}
        spaces={spaceChoices(spaces)}
        askSpace
        from={null}
        onAdded={(id) => {
          onShow({ open: id });
        }}
        onBlocked={(id) => {
          onShow({ sign_in: "refused_by_organization", connection: id });
        }}
      >
        {(busy) => (
          <div>
            <Button
              type="submit"
              action="connect"
              variant="primary"
              aria-disabled={busy ? true : undefined}
            >
              Sign in at Google
            </Button>
          </div>
        )}
      </ConnectGuide>
    </PageFrame>
  );
}
