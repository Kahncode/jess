// What didn't fit (features §7, D86; plan-week-1-panes.js): each task with why, and only the ways out that exist.
// Nothing leaves the list by itself.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Dot, Warning } from "@/components/surfaces";
import { length } from "@/routes/projects/words";
import { rulesQuery } from "@/routes/rules/data";
import { windowsQuery } from "@/routes/windows/data";
import { useFormat } from "@/shell/format";
import { type LeftOut, planQuery } from "./data";
import { type Row, useSettling, type Way } from "./use-settling";
import { factsOf, isSoon, type Known, shortWhen, whyLeft } from "./words";

const LENGTHS = [15, 45, 120];

type Settling = ReturnType<typeof useSettling>;

function useKnown(): Known {
  const { data: plan } = useQuery(planQuery);
  const { data: rules = [] } = useQuery(rulesQuery);
  const { data: windows = [] } = useQuery(windowsQuery);
  return { titles: plan?.titles ?? {}, rules, windows };
}

/** One button for each way out there is, in the order Jess gives them. */
function useOptions({ ways_out: ways, exception }: LeftOut): [label: string, way: Way][] {
  const format = useFormat();
  return ways.flatMap((way): [string, Way][] => {
    switch (way) {
      case "allow_exception": {
        if (!exception) return [];
        const { rule_id: rule, starts_at: at } = exception;
        return [[`Allow ${shortWhen(format, at)}`, { kind: "allow", rule, at }]];
      }
      case "next_week":
        return [["Move to next week", { kind: "next_week" }]];
      case "drop":
        return [["Drop it", { kind: "drop" }]];
      case "give_length":
        return LENGTHS.map((minutes) => [length(minutes), { kind: "length", minutes }]);
    }
  });
}

/** Why it didn't fit, and its ways out: the same in the list and on an objective. */
function Ways({ row, onSettle }: { row: Row; onSettle: Settling["settle"] }) {
  const format = useFormat();
  const known = useKnown();
  const { left, busy, problem } = row;
  return (
    <>
      <p className="small">{whyLeft(format, left, known)}</p>
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="What to do">
        {useOptions(left).map(([label, way]) => (
          <Button
            key={label}
            small
            disabled={busy}
            aria-busy={busy}
            onClick={() => void onSettle(left, way)}
          >
            <span className="num">{label}</span>
          </Button>
        ))}
        {left.ways_out.includes("give_length") && (
          <Link className="link small" to="/projects/$itemId" params={{ itemId: left.item_id }}>
            Another length
          </Link>
        )}
      </div>
      {problem && <Warning>{problem}</Warning>}
    </>
  );
}

function Done({ row, onUndo }: { row: Row; onUndo: () => void }) {
  return (
    <div className="p-next">
      <span className="min-w-0">
        {row.left.title}
        <br />
        <span className="small muted num">{row.done?.said}</span>
      </span>
      {row.done?.changeSetId && (
        <Button small action="undo" aria-label={`Undo: ${row.left.title}`} onClick={onUndo}>
          Undo
        </Button>
      )}
    </div>
  );
}

/** Its name, how long it takes and when it is due. */
function Head({ left }: { left: LeftOut }) {
  const format = useFormat();
  const now = new Date();
  const soon = isSoon(format, left, now);
  return (
    <div className="flex items-baseline gap-2">
      <b className="min-w-0 grow">{left.title}</b>
      <span className={["small num inline-flex items-center gap-2", soon ? "" : "muted"].join(" ")}>
        {soon && <Dot status="soon" />}
        {factsOf(format, left, now)}
      </span>
    </div>
  );
}

/** One task. The button pressed goes once it is settled, or undone: the focus stays on the task. */
function LeftRow({ row, settling, alone }: { row: Row; settling: Settling; alone?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  const { left, done, busy } = row;
  const settled = done !== null;
  useEffect(() => {
    if (busy || !pressed.current) return;
    pressed.current = false;
    const now = document.activeElement;
    if (!now || now === document.body || box.current?.contains(now)) box.current?.focus();
  }, [busy, settled]);
  return (
    <div
      ref={box}
      tabIndex={-1}
      role="group"
      aria-label={settled ? `${left.title}: ${done.said}` : left.title}
      className={alone ? "card" : settled ? "p-settled" : "p-left-out"}
    >
      {settled ? (
        <Done
          row={row}
          onUndo={() => {
            pressed.current = true;
            void settling.unsettle(row);
          }}
        />
      ) : (
        <>
          {!alone && <Head left={left} />}
          <Ways
            row={row}
            onSettle={(which, way) => {
              pressed.current = true;
              return settling.settle(which, way);
            }}
          />
        </>
      )}
    </div>
  );
}

/** "3 didn't fit" and each of them; nothing once there is none. `main`: it has the pane to itself. */
export function LeftList({ main }: { main?: boolean }) {
  const settling = useSettling();
  const { count } = settling;
  const title = count ? `${String(count)} didn't fit` : "Everything has a time";
  if (!settling.known || (!settling.rows.length && !main)) return null;
  return (
    <section className="p-section">
      {main ? <h2 className="p-panetitle">{title}</h2> : <h3>{title}</h3>}
      <div>
        {settling.rows.map((row) => (
          <LeftRow key={row.left.item_id} row={row} settling={settling} />
        ))}
      </div>
    </section>
  );
}

export function LeftOutPane() {
  return (
    <div className="p-main">
      <LeftList main />
    </div>
  );
}

/** The same reason and ways out on an objective's own pane; nothing when it has its time. */
export function LeftOne({ itemId }: { itemId: string }) {
  const settling = useSettling(itemId);
  const [row] = settling.rows;
  return row ? <LeftRow alone row={row} settling={settling} /> : null;
}
