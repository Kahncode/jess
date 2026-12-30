// What I found to connect, in a chat (daily-4-chats.js, Connect an app): its card, with the sign-in at its own site or its
// page in Settings when something is left to look at or to type, and what is behind it in the panel. A key is never typed
// in a chat.

import { useQuery } from "@tanstack/react-query";
import { Link, useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { useAnswerCard } from "@/routes/inbox/use-answer-card";
import { accountAddress } from "@/routes/settings/connections-data";
import {
  type Found,
  foundAddress,
  type FoundView,
  hasWarning,
  signsInThere,
  waysOf,
} from "@/routes/settings/found-data";
import { FoundFacts, LookFirst } from "@/routes/settings/found-facts";
import { type Fact, runByFact } from "@/routes/settings/found-words";
import { useConnectFound } from "@/routes/settings/use-found";
import { useAnswers } from "@/shell/answers-context";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import type { Chat } from "./data";

const LATER = "later";
// What a connection does from the start: reading at once, and everything else with your yes
const ALLOWED: Fact[] = [
  ["I can read", "At once"],
  ["I can change things", "Asking each time"],
];

function useSpaceOf(view: FoundView) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  return spaces.find(({ id }) => id === view.space_id) ?? spaces[0];
}

/** Nothing to look at first, and nothing to type: one press goes to its site. */
const goesStraight = (found: Found) => !hasWarning(found) && signsInThere(waysOf(found)[0]);

function Yes({ view, found }: { view: FoundView; found: Found }) {
  const router = useRouter();
  const space = useSpaceOf(view);
  const { busy, refused, connect } = useConnectFound(view, (id) => {
    void router.navigate({ href: accountAddress(id) });
  });
  if (!goesStraight(found) || !space)
    return (
      <Button
        action="show"
        variant={hasWarning(found) ? undefined : "primary"}
        onClick={() => void router.navigate({ href: foundAddress(view.id) })}
      >
        See what I found
      </Button>
    );
  return (
    <>
      <Button
        action="connect"
        variant="primary"
        disabled={busy}
        onClick={() => void connect({ space_id: space.id, only_you_write: false })}
      >
        {`Sign in at ${found.name}`}
      </Button>
      {busy && <Working words="Opening its site" />}
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}

export function ConnectCard({ view, back }: { view: FoundView; back: string }) {
  const answer = useAnswerCard(back);
  const { queued } = useAnswers();
  const [closed, setClosed] = useState(false);
  const space = useSpaceOf(view);
  const { card, found } = view;
  if (!card || !found || closed || queued.some(({ decisionId }) => decisionId === card.id))
    return null;
  const notNow = () => {
    setClosed(true);
    answer(card, { template: "choose", option: LATER }, "Not now", () => {
      setClosed(false);
    });
  };
  return (
    <>
      <LookFirst found={found} />
      <section className="card" aria-label={card.payload.title}>
        <h3>{card.payload.title}</h3>
        <FoundFacts
          found={found}
          brief
          more={[...(space ? [["Space", space.name] as Fact] : []), ...ALLOWED]}
        />
        <div className="flex flex-wrap items-center gap-2">
          <Yes view={view} found={found} />
          <Button action="later" onClick={notNow}>
            Not now
          </Button>
        </div>
      </section>
    </>
  );
}

/** Those you said yes to here: where their sign-in and their tools are. */
export function Connected({ chat }: { chat: Chat }) {
  return chat.connections.map(({ found, id, server_id, state }) =>
    state === "connected" && found && server_id ? (
      <p key={id} className="small muted">
        You said yes to {found.name}.{" "}
        <Link
          className="link"
          to="/settings/$page"
          params={{ page: "connections" }}
          search={{ open: server_id }}
        >
          Pick its tools
        </Link>
      </p>
    ) : null,
  );
}

/** Beside its card: whose it is, and what you can change before you connect it. */
export function AboutFound({ view }: { view: FoundView }) {
  const format = useFormat();
  const { found, id } = view;
  if (!found) return null;
  const facts: Fact[] = [...runByFact(format, found), ["Who writes in it", "Other people too"]];
  return (
    <section className="sec">
      <h3>{found.name}</h3>
      {found.why && <p>{found.why}</p>}
      <dl className="facts">
        {facts.map(([term, value]) => (
          <div className="contents" key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <Link
        className="link small"
        to="/settings/$page"
        params={{ page: "connections" }}
        search={{ found: id }}
      >
        Change these
      </Link>
    </section>
  );
}
