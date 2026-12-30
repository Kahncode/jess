// What you asked to connect (setup-connect-app.js, What I found and Found, with a warning): looked for, found or not, then
// what you choose about it and your yes. Nothing of yours goes to it before.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, type SubmitEvent, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { CodeInput } from "@/components/field";
import { Working } from "@/components/progress";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { SpaceChoice, WhoWrites } from "@/routes/settings/found-choices";
import {
  type Found,
  foundQuery,
  type FoundView,
  hasWarning,
  signsInThere,
  type Way,
  waysOf,
} from "@/routes/settings/found-data";
import { FoundFacts, LookFirst } from "@/routes/settings/found-facts";
import { looksOf, SIGN_IN } from "@/routes/settings/found-words";
import { KEY_HINT } from "@/routes/settings/service-keys";
import { useConnectFound } from "@/routes/settings/use-found";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

interface Go {
  /** Its page, once it is a connection. */
  onOpen: (serviceId: string) => void;
  /** Another one. */
  onAgain: () => void;
}

function Head({ title, about }: { title: string; about: string }) {
  return (
    <div>
      <h2>{title}</h2>
      <p className="muted">{about}</p>
    </div>
  );
}

function Again({ label, onAgain }: { label: string; onAgain: () => void }) {
  return (
    <Button action="show" onClick={onAgain}>
      {label}
    </Button>
  );
}

/** What your yes starts, in its button's words. */
function yesWords(found: Found, way: Way | undefined): string {
  if (signsInThere(way)) return `Sign in at ${found.name}`;
  return hasWarning(found) ? "Connect anyway" : "Connect";
}

function WaysIn({
  ways,
  way,
  onChange,
}: {
  ways: Way[];
  way: Way | undefined;
  onChange: (way: Way) => void;
}) {
  if (ways.length < 2) return null;
  return (
    <section className="sec">
      <span className="label">Another way to sign in</span>
      <div className="opts">
        <Segmented
          label="Sign-in"
          segments={ways.map((id) => ({ id, label: SIGN_IN[id] }))}
          value={way ?? null}
          onChange={(id) => {
            onChange(id as Way);
          }}
        />
      </div>
    </section>
  );
}

function WhatIFound({ view, found, onOpen, onAgain }: { view: FoundView; found: Found } & Go) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [picked, setPicked] = useState<string | null>(null);
  const [onlyYou, setOnlyYou] = useState(false);
  const ways = waysOf(found);
  const [way, setWay] = useState(ways[0]);
  const key = useRef<HTMLInputElement>(null);
  const { busy, refused, connect } = useConnectFound(view, onOpen);
  const space = picked ?? view.space_id ?? spaces[0]?.id;
  const warned = hasWarning(found);
  const looks = looksOf(useFormat(), found).length;
  // One of a configuration you pasted may have its key in the vault already
  const asksKey = way === "key" && view.server_id === null;
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!space) return;
    const typed = key.current?.value.trim() ?? "";
    if (key.current) key.current.value = "";
    const chosen = view.server_id === null && way ? { way } : {};
    void connect({ space_id: space, only_you_write: onlyYou, ...chosen }, typed);
  };
  return (
    <section aria-label={found.name}>
      <Head
        title={found.name}
        about={`Not connected yet. ${looks ? `Check ${looks === 1 ? "one thing" : `${String(looks)} things`} first.` : "This is what I found."}`}
      />
      <form className="two" onSubmit={submit}>
        <div className="page">
          <LookFirst found={found} />
          {found.why && <p className="read">{found.why}</p>}
          <FoundFacts found={found} />
          <SpaceChoice space={space} onChange={setPicked} />
        </div>
        <div className="page">
          <WhoWrites onlyYou={onlyYou} onChange={setOnlyYou} />
          <WaysIn ways={ways} way={way} onChange={setWay} />
          {asksKey && <CodeInput label={`${found.name} key`} ref={key} secret hint={KEY_HINT} />}
          {refused && <Warning>{refused}</Warning>}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              action="connect"
              type="submit"
              variant={warned ? undefined : "primary"}
              disabled={busy || !space}
            >
              {yesWords(found, way)}
            </Button>
            <Again label="Look for another" onAgain={onAgain} />
          </div>
          {busy && <Working words="Connecting it" />}
        </div>
      </form>
    </section>
  );
}

function Said({ title, about, children }: { title: string; about: string; children: ReactNode }) {
  return (
    <section className="page confirm" aria-label={title}>
      <Head title={title} about={about} />
      {children}
    </section>
  );
}

export function FoundPane({ id, onOpen, onAgain }: { id: string } & Go) {
  const { data: view, error } = useQuery(foundQuery(id));
  const again = (
    <div>
      <Again label="Look for another" onAgain={onAgain} />
    </div>
  );
  if (error && !view)
    return (
      <Said
        title="What I found"
        about={
          error instanceof ApiError && error.status === 404
            ? "I no longer have it. Ask me again."
            : "I couldn't read what I found. Try again."
        }
      >
        {again}
      </Said>
    );
  if (!view) return null;
  if (view.state === "looking")
    return (
      <Said title={view.asked} about="I look up how it connects, on its own pages.">
        <Working words="Looking it up" />
      </Said>
    );
  if (view.state === "connected" && view.server_id !== null) {
    const { server_id } = view;
    return (
      <Said title={view.found?.name ?? view.asked} about="You said yes to it.">
        <div>
          <Button
            action="show"
            variant="primary"
            onClick={() => {
              onOpen(server_id);
            }}
          >
            Open it
          </Button>
        </div>
      </Said>
    );
  }
  if (view.state !== "found" || !view.found)
    return (
      <Said title="I found no way to connect it" about={view.why ?? "You asked for it by name."}>
        {again}
      </Said>
    );
  return <WhatIFound view={view} found={view.found} onOpen={onOpen} onAgain={onAgain} />;
}
