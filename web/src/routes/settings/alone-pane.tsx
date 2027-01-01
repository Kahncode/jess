// The actions of one connection (setup-alone.js): what Jess does without asking, to take back or change, and what asks
// first, to allow in a space. A rule for one person is a row of its own, wherever it stands.

import { type ReactNode, useEffect, useRef, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { Line, Lines } from "@/components/surfaces";
import {
  type Action,
  allowedOf,
  askedFor,
  asksIn,
  type Entry,
  type Level,
  type Rule,
  type useAllow,
} from "@/routes/settings/alone-data";
import type { Space } from "@/routes/settings/data";

// From the most asking to the least
const LEVELS: { id: Level; label: string }[] = [
  { id: "ask", label: "Ask me" },
  { id: "tell", label: "Tell me after" },
  { id: "silent", label: "Just do it" },
];

/** "Add tasks from your pictures". */
const named = ({ does }: Action) => does.charAt(0).toUpperCase() + does.slice(1);

/** How much Jess asks for the action: what no permission goes beyond can't be chosen. */
function Levels({
  of,
  action,
  label,
  value,
  onChange,
}: {
  of: Entry;
  action: Action;
  label: string;
  value: Level;
  onChange: (level: Level) => void;
}) {
  const most = LEVELS.findIndex(({ id }) => id === action.ceiling);
  const offered = of.work ? LEVELS.filter(({ id }) => id !== "silent") : LEVELS;
  const segments = offered.map((level, i) => ({ ...level, disabled: i > most }));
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
  of: Entry;
  actions: Action[];
  spaces: Space[];
  allow: ReturnType<typeof useAllow>;
}

/** A rule of yours, to loosen, tighten or remove. */
function RuleLine({
  of,
  action,
  rule,
  spaces,
  allow,
}: Omit<PartProps, "actions"> & { action: Action; rule: Rule }) {
  const where = spaces.find(({ id }) => id === rule.space_id)?.name;
  const note = [where, rule.recipient && `only for ${rule.recipient}`].filter(Boolean).join(", ");
  const label = [named(action), note].filter(Boolean).join(", ");
  const takeBack = () => {
    allow.takeBack(rule);
  };
  return (
    <Line
      wrap
      main={<span data-rule={rule.id}>{named(action)}</span>}
      note={note}
      end={
        <>
          <Levels
            of={of}
            action={action}
            label={label}
            value={rule.level}
            onChange={(level) => {
              // Without a rule it asks. For one person, asking is a rule too: the others may not
              if (level === "ask" && rule.recipient === null) takeBack();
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
          {rule.recipient !== null && (
            <Button small action="delete" aria-label={`Remove: ${label}`} onClick={takeBack}>
              Remove
            </Button>
          )}
        </>
      }
    />
  );
}

const rulesOf = (actions: Action[], rules: (action: Action) => Rule[]) =>
  actions.flatMap((action) => rules(action).map((rule) => ({ action, rule })));

function Alone({ actions, ...on }: PartProps) {
  const rows = rulesOf(actions, allowedOf);
  if (!rows.length) return null;
  return (
    <section className="sec">
      <h3>I do these without asking</h3>
      <Lines>
        {rows.map(({ action, rule }) => (
          <RuleLine key={rule.id} action={action} rule={rule} {...on} />
        ))}
      </Lines>
    </section>
  );
}

/** What still asks: allowed in the space given. */
function AskingLine({
  of,
  action,
  space,
  note,
  allow,
}: Pick<PartProps, "of" | "allow"> & { action: Action; space: Space; note?: string }) {
  return (
    <Line
      wrap
      main={named(action)}
      note={note}
      end={
        <Levels
          of={of}
          action={action}
          label={`${named(action)}, ${space.name}`}
          value="ask"
          onChange={(level) => {
            const { connection } = of;
            allow.allow({ connection, action: action.action, space_id: space.id, level });
          }}
        />
      }
    />
  );
}

/** Kinds of work, each in the space it is for. */
function AskingWork({ of, actions, spaces, allow }: PartProps) {
  const rows = actions.flatMap((action) => {
    const space = spaces.find(({ id }) => id === action.space_id);
    return space && asksIn(action, space.id) ? [{ action, space }] : [];
  });
  if (!rows.length) return null;
  return (
    <section className="sec">
      <h3>These ask first</h3>
      <Lines>
        {rows.map(({ action, space }) => (
          <AskingLine key={action.action} {...{ of, action, space, allow }} note={space.name} />
        ))}
      </Lines>
    </section>
  );
}

function Asking({ actions, ...on }: PartProps) {
  const { of, spaces, allow } = on;
  const [chosen, setChosen] = useState<string | null>(null);
  const space = spaces.find(({ id }) => id === chosen) ?? spaces[0];
  if (!space) return null;
  const asking = actions.filter((action) => asksIn(action, space.id));
  const forOne = rulesOf(actions, askedFor).filter(({ rule }) => rule.space_id === space.id);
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
      {asking.length + forOne.length > 0 ? (
        <Lines>
          {asking.map((action) => (
            <AskingLine key={action.action} {...{ of, action, space, allow }} />
          ))}
          {forOne.map(({ action, rule }) => (
            <RuleLine key={rule.id} action={action} rule={rule} {...on} />
          ))}
        </Lines>
      ) : (
        <p className="muted">Nothing: you allowed all of it.</p>
      )}
    </section>
  );
}

/** What is typed is in the action's name, or in the address a rule of it is for. */
function matches(action: Action, typed: string): boolean {
  const words = [action.does, ...action.rules.map(({ recipient }) => recipient ?? "")];
  return words.some((text) => text.toLowerCase().includes(typed));
}

function Find({
  total,
  value,
  onFind,
}: {
  total: number;
  value: string;
  onFind: (v: string) => void;
}) {
  return (
    <span className="field search">
      <Icon name="search" />
      <input
        type="search"
        aria-label="Find an action"
        placeholder={`Find one of ${String(total)} actions`}
        value={value}
        onChange={(event) => {
          onFind(event.target.value);
        }}
      />
    </span>
  );
}

/** `rule`: the one the page was opened for, brought into view. */
export function AlonePane({
  rule,
  ...on
}: Omit<PartProps, "actions"> & { rule?: string | undefined }) {
  const { of } = on;
  const [find, setFind] = useState("");
  const pane = useRef<HTMLElement>(null);
  useEffect(() => {
    const line = rule && pane.current?.querySelector(`[data-rule="${CSS.escape(rule)}"]`);
    const pressed =
      line && line.closest(".line")?.querySelector<HTMLElement>("[aria-pressed=true]");
    if (pressed) pressed.focus();
  }, [rule]);
  const typed = find.trim().toLowerCase();
  const actions = of.actions.filter((action) => matches(action, typed));
  let body: ReactNode = <p className="muted">Nothing matches.</p>;
  if (actions.length)
    body = (
      <>
        <Alone {...on} actions={actions} />
        {of.work ? <AskingWork {...on} actions={actions} /> : <Asking {...on} actions={actions} />}
      </>
    );
  return (
    <section ref={pane} aria-label={of.title}>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="grid gap-1">
          <h2>{of.title}</h2>
          {of.note && <p className="small muted">{of.note}</p>}
        </div>
        <Find total={of.actions.length} value={find} onFind={setFind} />
      </div>
      {!of.actions.some((action) => allowedOf(action).length) && (
        <p>Nothing here happens without your yes.</p>
      )}
      {body}
    </section>
  );
}
