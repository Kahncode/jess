// Another agent of yours, open in Connections (features §18b, setup-agents.js): what its key may do, where and until
// when, each saved at once; what it did lately; New key, and Remove.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Line, Lines, Warning } from "@/components/surfaces";
import { LimitsPart, RightsPart, SpacesPart } from "@/routes/settings/agent-fields";
import { MadePane } from "@/routes/settings/agent-made";
import { useAgentWrites } from "@/routes/settings/agent-writes";
import { aboutKey, type AgentPage, agentQuery, type ShownKey } from "@/routes/settings/agents-data";
import { Section } from "@/routes/settings/parts";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

function Lately({ agent }: { agent: AgentPage }) {
  const format = useFormat();
  return (
    <Section title="Lately">
      {agent.lately.length ? (
        <Lines>
          {agent.lately.map(({ id, summary, created_at, waiting }) => (
            <Line
              key={id}
              main={summary}
              note={`${format.when(created_at)}${waiting ? ". Waiting for your yes" : ""}`}
            />
          ))}
        </Lines>
      ) : (
        <p className="muted">Nothing yet.</p>
      )}
      <p>
        <Link className="link" to="/activity" search={{ agent: agent.id }}>
          All it did
        </Link>
      </p>
    </Section>
  );
}

type Asked = "replace" | "remove";

/** The question before a new key, or before it is removed. */
function Asking({
  agent,
  asked,
  onAsked,
  onYes,
}: {
  agent: AgentPage;
  asked: Asked | null;
  onAsked: (asked: Asked | null) => void;
  onYes: (asked: Asked) => void;
}) {
  const dialog = (which: Asked) => ({
    open: asked === which,
    keep: "Keep it",
    onClose: () => {
      onAsked(null);
    },
    onConfirm: () => {
      onAsked(null);
      onYes(which);
    },
  });
  return (
    <>
      <ConfirmDialog
        {...dialog("replace")}
        title={`Make a new key for ${agent.name}?`}
        text="The key it has now stops working at once. It comes back in when you give it the new one."
        confirm="Make a new key"
      />
      <ConfirmDialog
        {...dialog("remove")}
        title={`Remove ${agent.name}?`}
        text="Its key stops working at once. What it did stays, and what it added still waits for your yes."
        confirm="Remove"
      />
    </>
  );
}

/** Its name, New key and Remove: both ask first, as neither can be undone. */
function Head({ agent, onYes }: { agent: AgentPage; onYes: (asked: Asked) => void }) {
  const format = useFormat();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [asked, setAsked] = useState<Asked | null>(null);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2>{agent.name}</h2>
        <p className="muted">{aboutKey(agent, spaces, format)}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          action="connect"
          onClick={() => {
            setAsked("replace");
          }}
        >
          New key
        </Button>
        <Button
          action="delete"
          variant="delete"
          onClick={() => {
            setAsked("remove");
          }}
        >
          Remove
        </Button>
      </div>
      <Asking agent={agent} asked={asked} onAsked={setAsked} onYes={onYes} />
    </div>
  );
}

/** The last day its key works: Never at once, a day once its field is left. */
function Ends({
  saved,
  onSave,
}: {
  saved: string | null;
  onSave: (day: string | null) => Promise<void>;
}) {
  const [typed, setTyped] = useState<string | null>(null);
  const save = async (day: string | null) => {
    await onSave(day);
    // Unless another is being typed by now
    setTyped((now) => (now === day ? null : now));
  };
  return (
    <LimitsPart
      day={typed ?? saved}
      onDay={(day) => {
        setTyped(day);
        if (day === null && saved !== null) void save(null);
      }}
      onLeave={() => {
        if (typed && typed !== saved) void save(typed);
      }}
    />
  );
}

function Opened({ agent, onRemoved }: { agent: AgentPage; onRemoved: () => void }) {
  // A new key's secret is in this state alone: gone with the page
  const [made, setMade] = useState<ShownKey>();
  const { shown, refused, setRefused, change, replace, remove } = useAgentWrites(agent);
  if (made)
    return (
      <MadePane
        made={made}
        onDone={() => {
          setMade(undefined);
        }}
      />
    );
  const act = async (asked: Asked) => {
    if (asked === "replace") setMade(await replace());
    else if (await remove()) onRemoved();
  };
  return (
    <section className="page" aria-label={agent.name}>
      <Head agent={shown} onYes={(asked) => void act(asked)} />
      {refused && <Warning>{refused}</Warning>}
      <div className="two">
        <div className="page">
          <RightsPart rights={shown} onChange={(rights) => void change(rights)} />
          <SpacesPart
            chosen={shown.space_ids}
            onChange={(space_ids) => {
              if (space_ids.length) void change({ space_ids });
              else setRefused("It needs at least one space. To keep it out, remove it.");
            }}
          />
        </div>
        <div className="page">
          <Lately agent={agent} />
          <Ends saved={shown.ends_on} onSave={(ends_on) => change({ ends_on })} />
        </div>
      </div>
    </section>
  );
}

export function AgentPane({ id, onRemoved }: { id: string; onRemoved: () => void }) {
  const { data: agent } = useQuery(agentQuery(id));
  return agent ? <Opened agent={agent} onRemoved={onRemoved} /> : null;
}
