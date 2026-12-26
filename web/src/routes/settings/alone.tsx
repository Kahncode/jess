// Settings, What I can do alone (setup-alone.js): for each connection, what Jess does without asking, to take back or
// change, and what asks first, to allow in a space.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Segmented } from "@/components/segmented";
import { Line, Lines, Warning } from "@/components/surfaces";
import {
  type Action,
  allowedOf,
  asksIn,
  type ConnectionActions,
  type Level,
  trustQuery,
  useAllow,
} from "@/routes/settings/alone-data";
import type { Space } from "@/routes/settings/data";
import { Section } from "@/routes/settings/parts";
import { spacesQuery } from "@/shell/queries";

// From the most asking to the least
const LEVELS: { id: Level; label: string }[] = [
  { id: "ask", label: "Ask me" },
  { id: "tell", label: "Tell me after" },
  { id: "silent", label: "Just do it" },
];

/** "Add tasks from your pictures". */
const named = ({ does }: Action) => does.charAt(0).toUpperCase() + does.slice(1);

type Allow = ReturnType<typeof useAllow>;

/** How much Jess asks for the action: what no permission goes beyond can't be chosen. */
function Levels({
  action,
  label,
  value,
  onChange,
}: {
  action: Action;
  label: string;
  value: Level;
  onChange: (level: Level) => void;
}) {
  const most = LEVELS.findIndex(({ id }) => id === action.ceiling);
  const segments = LEVELS.map((level, i) => ({ ...level, disabled: i > most }));
  return (
    <Segmented
      label={label}
      segments={segments}
      value={value}
      onChange={(id) => {
        if (id !== value) onChange(id as Level);
      }}
    />
  );
}

interface PartProps {
  of: ConnectionActions;
  spaces: Space[];
  allow: Allow;
}

function Alone({ of, spaces, allow }: PartProps) {
  const rows = of.actions.flatMap((action) => allowedOf(action).map((rule) => ({ action, rule })));
  if (!rows.length) return <p>Nothing here happens without your yes.</p>;
  return (
    <section className="sec">
      <h3>I do these without asking</h3>
      <Lines>
        {rows.map(({ action, rule }) => {
          const where = spaces.find(({ id }) => id === rule.space_id)?.name;
          const note = [where, rule.recipient && `only to ${rule.recipient}`].filter(Boolean);
          return (
            <Line
              key={rule.id}
              wrap
              main={named(action)}
              note={note.join(", ")}
              end={
                <Levels
                  action={action}
                  label={[named(action), ...note].join(", ")}
                  value={rule.level}
                  onChange={(level) => {
                    if (level === "ask") allow.takeBack(rule);
                    else
                      allow.allow({
                        connection: of.connection,
                        action: action.action,
                        space_id: rule.space_id,
                        recipient: rule.recipient,
                        level,
                      });
                  }}
                />
              }
            />
          );
        })}
      </Lines>
    </section>
  );
}

function Asking({ of, spaces, allow }: PartProps) {
  const [chosen, setChosen] = useState<string | null>(null);
  const space = spaces.find(({ id }) => id === chosen) ?? spaces[0];
  if (!space) return null;
  const actions = of.actions.filter((action) => asksIn(action, space.id));
  return (
    <section className="sec">
      <h3>These ask first</h3>
      {spaces.length > 1 && (
        <Segmented
          label="Space"
          segments={spaces.map(({ id, name }) => ({ id, label: name }))}
          value={space.id}
          onChange={setChosen}
        />
      )}
      {actions.length ? (
        <Lines>
          {actions.map((action) => (
            <Line
              key={action.action}
              wrap
              main={named(action)}
              end={
                <Levels
                  action={action}
                  label={`${named(action)}, ${space.name}`}
                  value="ask"
                  onChange={(level) => {
                    allow.allow({
                      connection: of.connection,
                      action: action.action,
                      space_id: space.id,
                      level,
                    });
                  }}
                />
              }
            />
          ))}
        </Lines>
      ) : (
        <p className="muted">Nothing: you allowed all of it.</p>
      )}
    </section>
  );
}

export function AlonePage() {
  const { data: connections } = useQuery(trustQuery);
  const { data: spaces } = useQuery(spacesQuery);
  const allow = useAllow();
  if (!connections || !spaces) return null;
  return (
    <div className="page">
      <p className="muted read">
        What only affects you and can be undone, I do when you ask for it in a chat. Everything else
        asks first, unless you allow it here or on a card.
      </p>
      {allow.refused && <Warning>{allow.refused}</Warning>}
      {connections
        .filter(({ actions }) => actions.length)
        .map((of) => (
          <Section key={of.connection} title={of.name}>
            <Alone of={of} spaces={spaces} allow={allow} />
            <Asking of={of} spaces={spaces} allow={allow} />
          </Section>
        ))}
    </div>
  );
}
