// The morning brief over Today (daily-1-today.js, "Morning brief"): what the page under it doesn't say, in one minute.
// Its first lines are by a model; code picked every row.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Markdown } from "@/components/markdown";
import { usePhone } from "@/lib/phone";
import { written } from "@/lib/markers";
import type { Shown } from "@/routes/inbox/data";
import { useFinish } from "@/routes/projects/use-finish";
import type { PartRow, RoutineRun, ShownPart } from "@/routes/routines/runs";
import { addDays } from "@/routes/week/data";
import { useFormat } from "@/shell/format";
import { Listen } from "@/shell/listen";
import { RoutinePart } from "./routine-part";
import { toRead } from "./routine-rows";
import { columnsOf, partsOf } from "./brief-parts";
import { DidIt, Finishing } from "./did-it";
import { slippedQuery } from "./slipped";
import { type Brief as BriefState, dayOfRun } from "./use-brief";

/** "I did it", on what slipped and isn't done since. */
function useDidIt(run: RoutineRun) {
  const finish = useFinish();
  const { data } = useQuery(slippedQuery(addDays(dayOfRun(useFormat(), run), -1)));
  const open = new Set(data?.tasks.flatMap(({ done, item_id: id }) => (done ? [] : [id])));
  const endOf = (row: PartRow) =>
    row.link?.to === "item" && row.note !== "New" && open.has(row.link.id) ? (
      <DidIt id={row.link.id} title={row.text} finish={finish} />
    ) : undefined;
  return { finish, endOf };
}

/** Opened again from its link, it takes the focus the link had. */
function useFocusOpened(opened: boolean) {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (opened) title.current?.focus();
  }, [opened]);
  return title;
}

export interface BriefProps {
  brief: BriefState;
  /** It was opened from its link. */
  opened: boolean;
  onClose: () => void;
  cards: readonly Shown[];
  readOnly: boolean;
}

export function Brief({ brief, opened, onClose, cards, readOnly }: BriefProps) {
  const { run } = brief;
  const format = useFormat();
  const phone = usePhone();
  const title = useFocusOpened(opened);
  const { finish, endOf } = useDidIt(run);
  const parts = partsOf(run);
  const lines = run.lines?.length ? run.lines.join(" ") : "";
  const drawn = (part: ShownPart) => (
    <RoutinePart
      key={part.id}
      runId={run.run_id}
      part={part}
      cards={cards}
      readOnly={readOnly}
      endOf={readOnly || part.kind !== "brief.since" ? undefined : endOf}
    />
  );
  return (
    <section className="card brief" aria-labelledby="brief-title">
      <div className="today-head">
        <h2 id="brief-title" ref={title} tabIndex={-1}>
          Your morning brief
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          <Listen
            id={`routine ${run.run_id}`}
            text={toRead(format, run.lines, parts)}
            what="your morning brief"
          />
          <Button small action="close" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
      {lines && <Markdown className="brief-lines" text={written(format, lines)} />}
      <Finishing finish={finish} />
      {parts.length > 0 && (
        <div className="brief-parts">
          {phone
            ? parts.map(drawn)
            : columnsOf(parts).map((column) => (
                <div key={column[0]?.id} className="today-stack">
                  {column.map(drawn)}
                </div>
              ))}
        </div>
      )}
    </section>
  );
}
