// Settings, Connections, From a configuration (setup-connect-app.js, Add a connection; tech §5.2): what another assistant
// uses, pasted whole. It may hold keys, so it is read from the field when it is sent, and in no state; what can't run
// here is said, one reason each.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useId, useRef, useState } from "react";

import { ApiError, dataOf, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Working } from "@/components/progress";
import { Segmented } from "@/components/segmented";
import { Line, Lines, Warning } from "@/components/surfaces";
import { CSRF_HEADER } from "@/lib/api";
import { noteAnswer } from "@/lib/updating";
import { PageFrame } from "@/routes/settings/connect-page";
import { refusalText } from "@/routes/settings/data";
import { Section } from "@/routes/settings/section";
import { CANNOT_RUN, REFUSALS, servicesQuery } from "@/routes/settings/services-data";
import { readAgain } from "@/shell/live";
import { spacesQuery } from "@/shell/queries";

type Read = Schemas["ReadConfiguration"];

/** As a secret's value goes (lib/secure-field.ts): its bytes alone, sent once, and no answer says them back. */
async function sendConfiguration(spaceId: string, text: string): Promise<Read> {
  const response = await fetch(`/api/mcp/configurations?space_id=${encodeURIComponent(spaceId)}`, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/octet-stream",
      [CSRF_HEADER]: "1",
    },
    body: new TextEncoder().encode(text),
  });
  const body: unknown = await response.json().catch(() => null);
  noteAnswer(response, body);
  if (!response.ok) {
    throw new ApiError(response.status, (body as { error?: string } | null)?.error ?? null, body);
  }
  return dataOf({ data: body as Read, response });
}

function useConfiguration(onOpen: (id: string) => void) {
  const client = useQueryClient();
  const field = useRef<HTMLTextAreaElement>(null);
  const [read, setRead] = useState<Read | null>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (spaceId: string) => {
    const text = field.current?.value.trim();
    if (!field.current || !text || busy) return;
    setBusy(true);
    setRefused("");
    setRead(null);
    try {
      const found = await sendConfiguration(spaceId, text);
      field.current.value = "";
      await readAgain(client, servicesQuery.queryKey, ["secrets"]);
      const [first] = found.servers;
      if (first && found.servers.length === 1 && !found.refused.length) onOpen(first.id);
      else setRead(found);
    } catch (error) {
      setRefused(refusalText(error, REFUSALS));
    }
    setBusy(false);
  };
  return { field, read, refused, busy, submit };
}

function WhatIFound({ read, onOpen }: { read: Read; onOpen: (id: string) => void }) {
  return (
    <Section title="What I found">
      <Lines>
        {read.servers.map(({ id, name }) => (
          <Line
            key={id}
            main={name}
            note="It can run here"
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
          <Line key={name} main={`${name} can't run here`} note={CANNOT_RUN[why]} />
        ))}
      </Lines>
    </Section>
  );
}

export function ConfigurationPage({
  onBack,
  onOpen,
}: {
  onBack: () => void;
  onOpen: (id: string) => void;
}) {
  const id = useId();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [chosen, setChosen] = useState<string | null>(null);
  const { field, read, refused, busy, submit } = useConfiguration(onOpen);
  const space = chosen ?? spaces[0]?.id;
  return (
    <PageFrame
      title="From a configuration"
      about="An MCP server another assistant uses. I run it on your server, apart from everything else."
      onBack={onBack}
    >
      <form
        className="sec"
        onSubmit={(event: SubmitEvent<HTMLFormElement>) => {
          event.preventDefault();
          if (space) void submit(space);
        }}
      >
        <label className="label" htmlFor={id}>
          Its configuration
        </label>
        <textarea
          id={id}
          ref={field}
          className="write"
          rows={8}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          placeholder={'{ "mcpServers": { … } }'}
        />
        <span className="small muted">
          Its keys go straight to your vault. Nothing runs before you say yes to it.
        </span>
        <Segmented
          label="Space"
          segments={spaces.map(({ id: value, name }) => ({ id: value, label: name }))}
          value={space ?? null}
          onChange={setChosen}
        />
        <div>
          <Button action="forward" variant="primary" type="submit" disabled={busy || !space}>
            Look it up
          </Button>
        </div>
      </form>
      {busy && <Working words="Reading it" />}
      {refused && <Warning>{refused}</Warning>}
      {read && <WhatIFound read={read} onOpen={onOpen} />}
    </PageFrame>
  );
}
