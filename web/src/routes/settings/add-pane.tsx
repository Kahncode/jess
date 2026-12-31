// Add a connection (setup-connect-app.js): one field, for its name, its address, what it should do, or what another
// assistant uses. The last may hold keys, so it is read from the field when it is sent, in no state, and goes where it is
// read without a model; what of it can't be connected is said, one reason each. Google's own guides are under it.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type SubmitEvent, useId, useRef, useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Working } from "@/components/progress";
import { Line, Lines, Warning } from "@/components/surfaces";
import { SpaceChoice } from "@/routes/settings/found-choices";
import {
  isConfiguration,
  type ReadConfiguration,
  sendConfiguration,
} from "@/routes/settings/found-data";
import { Section } from "@/routes/settings/section";
import { CANNOT_RUN, serviceRefusal, servicesQuery } from "@/routes/settings/services-data";
import { readAgain } from "@/shell/live";
import { spacesQuery } from "@/shell/queries";

interface Go {
  onFound: (foundId: string) => void;
  onOpen: (serviceId: string) => void;
}

function useLookUp({ onFound, onOpen }: Go) {
  const client = useQueryClient();
  const field = useRef<HTMLTextAreaElement>(null);
  const [read, setRead] = useState<ReadConfiguration | null>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const configure = async (text: string, spaceId: string) => {
    const said = await sendConfiguration(spaceId, text);
    if (field.current) field.current.value = "";
    await readAgain(client, servicesQuery.queryKey, ["secrets"]);
    const [first] = said.servers;
    if (first && said.servers.length === 1 && !said.refused.length) onOpen(first.id);
    else setRead(said);
  };
  const submit = async (spaceId: string | undefined) => {
    const text = field.current?.value.trim();
    if (!text || busy) return;
    setBusy(true);
    setRefused("");
    setRead(null);
    try {
      if (isConfiguration(text)) {
        if (spaceId) await configure(text, spaceId);
      } else {
        const body = { asked: text };
        onFound((await send((init) => api.POST("/api/mcp/found", { body, ...init }))).id);
      }
    } catch (error) {
      setRefused(serviceRefusal(error));
    }
    setBusy(false);
  };
  return { field, read, refused, busy, submit };
}

function OfConfiguration({ read, onOpen }: { read: ReadConfiguration } & Pick<Go, "onOpen">) {
  return (
    <Section title="What I found">
      <Lines>
        {read.servers.map(({ id, name }) => (
          <Line
            key={id}
            main={name}
            note="Not connected yet"
            end={
              <Button
                action="show"
                small
                aria-label={`Open ${name}`}
                onClick={() => {
                  onOpen(id);
                }}
              >
                Open
              </Button>
            }
          />
        ))}
        {read.refused.map(({ name, why }) => (
          <Line key={name} main={`I can't connect ${name}`} note={CANNOT_RUN[why]} />
        ))}
      </Lines>
    </Section>
  );
}

function LookUp({ onFound, onOpen }: Go) {
  const id = useId();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [chosen, setChosen] = useState<string | null>(null);
  // Whether it is one, never what is in it
  const [configuration, setConfiguration] = useState(false);
  const { field, read, refused, busy, submit } = useLookUp({ onFound, onOpen });
  const space = chosen ?? spaces[0]?.id;
  return (
    <>
      <form
        className="contents"
        onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
          event.preventDefault();
          void submit(space);
        }}
      >
        <div className="sec">
          <label className="label" htmlFor={id}>
            What do you want to connect?
          </label>
          <textarea
            id={id}
            ref={field}
            className="write"
            rows={3}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            placeholder="Its name, its address, or a configuration from another assistant"
            onChange={(event) => {
              setConfiguration(isConfiguration(event.target.value));
            }}
          />
          {configuration && (
            <>
              <span className="small muted">
                Its keys go straight to your vault. Nothing runs before you say yes to it.
              </span>
              <SpaceChoice space={space} onChange={setChosen} />
            </>
          )}
        </div>
        <div>
          <Button
            action="show"
            variant="primary"
            type="submit"
            disabled={busy || (configuration && !space)}
          >
            Look it up
          </Button>
        </div>
      </form>
      {busy && <Working words={configuration ? "Reading it" : "Looking it up"} />}
      {refused && <Warning>{refused}</Warning>}
      {read && <OfConfiguration read={read} onOpen={onOpen} />}
    </>
  );
}

function GuideLine({ name, note, onOpen }: { name: string; note: string; onOpen: () => void }) {
  return (
    <button type="button" className="line link-line" onClick={onOpen}>
      <span>
        {name}
        <br />
        <span className="small muted">{note}</span>
      </span>
      <Icon name="right" />
    </button>
  );
}

export function AddPane({
  onGoogle,
  onMaps,
  ...go
}: { onGoogle: () => void; onMaps: () => void } & Go) {
  return (
    <section className="page confirm" aria-label="Add a connection">
      <div>
        <h2>Add a connection</h2>
        <p className="muted">
          Any app or service. I look up how it connects today, and show you before I connect
          anything.
        </p>
      </div>
      <LookUp {...go} />
      <p className="small muted">
        Not sure which one?{" "}
        <Link className="link" to="/chats" search={{ open: "new" }}>
          Ask me in a chat
        </Link>
        , and I compare what there is.
      </p>
      <Section title="With a guide">
        <Lines>
          <GuideLine name="Google" note="Calendars, mail, files and contacts" onOpen={onGoogle} />
          <GuideLine name="Google Maps" note="Places, with a key of yours" onOpen={onMaps} />
        </Lines>
      </Section>
    </section>
  );
}
