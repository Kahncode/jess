// Automations (features §9, jess-automations.js): everything Jess does by itself, in its groups, beside the one open.
// On top, how many run, wait and failed, Add a routine and Pause a space; while a space is paused, that, with Resume. On a phone the
// open one replaces the list.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import type { Formatter } from "@/lib/format";
import { NewRoutine } from "@/routes/routines/adding";
import { useRoutineWrites } from "@/routes/routines/writes";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { SpacePauseCard } from "./cards";
import { type Automation, counts, idOf, NEW_ROUTINE } from "./data";
import { AutomationList } from "./list";
import { AutomationPane } from "./pane";
import { useAutomations } from "./use-automations";
import { untilWords } from "./words";
import { type AutomationWrites, useAutomationWrites } from "./writes";

type Space = Schemas["SpaceListed"];

/** "2 running, 14 waiting. $3.90 this month." */
function topLine(format: Formatter, automations: readonly Automation[]): string {
  const cost = automations.reduce((sum, each) => sum + each.cost, 0);
  const said = counts(automations);
  return automations.length ? `${said} ${format.dollars(cost)} this month.` : said;
}

/** A space paused: until when, what it holds, and Resume. */
function PausedSpace({ space, writes }: { space: Space; writes: AutomationWrites }) {
  const format = useFormat();
  const until = untilWords(format, space.paused?.until ?? null);
  return (
    <div className="screen-top">
      <div className="grow">
        <h1>{space.name} is paused</h1>
        <p className="muted">
          {until.slice(0, 1).toUpperCase()}
          {until.slice(1)}. Its routines skip their times and catch nothing up. Your reminders still
          come.
        </p>
      </div>
      <Button action="run" variant="primary" onClick={() => void writes.resumeSpace(space.id)}>
        Resume {space.name}
      </Button>
    </div>
  );
}

function Top({
  line,
  writes,
  onAdd,
}: {
  line: string;
  writes: AutomationWrites;
  onAdd: () => void;
}) {
  const [pausing, setPausing] = useState(false);
  return (
    <>
      <div className="screen-top">
        <div className="grow">
          <h1>Automations</h1>
          <p className="small muted">{line}</p>
        </div>
        <Button action="add" onClick={onAdd}>
          Add a routine
        </Button>
        <Button
          action="pause"
          aria-expanded={pausing}
          onClick={() => {
            setPausing(true);
          }}
        >
          Pause a space
        </Button>
      </div>
      {pausing && (
        <div className="screen-top">
          <SpacePauseCard
            writes={writes}
            onClose={() => {
              setPausing(false);
            }}
          />
        </div>
      )}
    </>
  );
}

/** Adding a routine, in the pane: once it is there it runs once, and opens. */
function Adding({ writes }: { writes: AutomationWrites }) {
  const navigate = useNavigate();
  const routines = useRoutineWrites();
  return (
    <NewRoutine
      writes={routines}
      onAdded={(routine) => {
        void navigate({
          to: "/automations",
          search: { open: `routine:${routine}` },
          replace: true,
          // All that was typed is saved
          ignoreBlocker: true,
        });
        void writes.runNow(routine);
      }}
      onLeave={() => void navigate({ to: "/automations" })}
    />
  );
}

export function AutomationsScreen({ open }: { open?: string | undefined }) {
  const format = useFormat();
  const state = useAutomations(open);
  const writes = useAutomationWrites();
  const { data: spaces = [] } = useQuery(spacesQuery);
  const navigate = useNavigate();
  const paused = spaces.filter((space) => space.paused);
  return (
    <div className="screen">
      <div className="tops">
        {paused.length ? (
          paused.map((space) => <PausedSpace key={space.id} space={space} writes={writes} />)
        ) : (
          <Top
            line={topLine(format, state.all)}
            writes={writes}
            onAdd={() => void navigate({ to: "/automations", search: { open: NEW_ROUTINE } })}
          />
        )}
      </div>
      <div className="panes" data-open={state.opened || state.adding ? "entry" : "list"}>
        <div className="pane-list">
          <AutomationList state={state} />
        </div>
        <div className="pane">
          <button
            type="button"
            className="link back"
            onClick={() => {
              state.show(null);
            }}
          >
            <Icon name="left" />
            Automations
          </button>
          {state.adding && <Adding writes={writes} />}
          {state.pane && (
            <AutomationPane
              key={idOf(state.pane)}
              automation={state.pane}
              state={state}
              writes={writes}
            />
          )}
        </div>
      </div>
    </div>
  );
}
