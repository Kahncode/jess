// Automations' list (jess-automations.js): the filters by space and kind, then the groups, each row with its kind's
// icon, its name, a line under it and its next time.

import { useQuery } from "@tanstack/react-query";

import { LinkButton } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { useFormat } from "@/shell/format";
import { SpaceSwitcher } from "@/shell/space-switcher";
import { isEmpty, routinesQuery } from "@/routes/routines/data";
import { type Automation, byGroup, idOf, type Kind, KINDS } from "./data";
import type { AutomationsState } from "./use-automations";
import { subLine } from "./words";

const ANY = "any";
const KIND_SEGMENTS = [
  { id: ANY, label: "Any" },
  ...(Object.keys(KINDS) as Kind[]).map((kind) => ({ id: kind, label: KINDS[kind].filter })),
];

/** On the right: its time today, its day and time later, Failed for a failed one. */
function Right({ automation }: { automation: Automation }) {
  const format = useFormat();
  if (automation.group === "failed")
    return (
      <span className="row small">
        <span className="dot failed" />
        Failed
      </span>
    );
  const next = automation.next_at ?? null;
  if (next === null || automation.group === "paused") return null;
  return automation.group === "today" ? format.time(next) : format.when(next);
}

function Row({
  automation,
  on,
  empty,
  onOpen,
}: {
  automation: Automation;
  on: boolean;
  /** A routine with every part off: it doesn't run. */
  empty: boolean;
  onOpen: () => void;
}) {
  const format = useFormat();
  const sub = empty ? "Every part is off" : subLine(format, automation);
  return (
    <button
      type="button"
      className="list-row ic"
      data-automation={idOf(automation)}
      aria-current={on ? "true" : undefined}
      onClick={onOpen}
    >
      <Icon name={KINDS[automation.kind].icon} />
      <span>
        {automation.name}
        {sub && (
          <>
            <br />
            <span className="small muted">{sub}</span>
          </>
        )}
      </span>
      <span className="small muted num">
        <Right automation={automation} />
      </span>
    </button>
  );
}

function Nothing({ state }: { state: AutomationsState }) {
  if (!state.filtered) return <p className="muted none">Nothing runs by itself yet.</p>;
  return (
    <div className="none grid justify-items-start gap-2">
      <p className="muted">Nothing matches.</p>
      <LinkButton onClick={state.clear}>Clear filters</LinkButton>
    </div>
  );
}

export function AutomationList({ state }: { state: AutomationsState }) {
  const { data: routines = [] } = useQuery(routinesQuery);
  const empty = new Set(routines.filter(isEmpty).map(({ runs_as }) => runs_as));
  return (
    <>
      <div className="filters">
        <SpaceSwitcher />
        <Segmented
          label="Kind"
          segments={KIND_SEGMENTS}
          value={state.kind ?? ANY}
          onChange={(id) => {
            state.setKind(id === ANY ? null : (id as Kind));
          }}
        />
      </div>
      {byGroup(state.shown).map(({ group, label, automations }) => (
        <div className="group" key={group}>
          <span className="label">{label}</span>
          {automations.map((automation) => (
            <Row
              key={idOf(automation)}
              automation={automation}
              on={automation === state.pane}
              empty={empty.has(automation.routine ?? "")}
              onOpen={() => {
                state.show(automation);
              }}
            />
          ))}
        </div>
      ))}
      {state.query.data && !state.shown.length && <Nothing state={state} />}
    </>
  );
}
