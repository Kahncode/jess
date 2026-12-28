// Beside the cards about the plan (daily-1-planning.js): the task that doesn't fit and why the days until then are
// full, what would move, from when to when, or the times a task had without being done.

import { useQuery } from "@tanstack/react-query";

import { Line, Lines } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { hoursFact, shortWhen, whyFull } from "@/routes/inbox/plan-words";
import { type BesideOf, besideOf } from "@/routes/inbox/time-words";
import { canHappenQuery } from "@/routes/projects/when/data";
import { length } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";

const DATE = 10;

function NoFit({ beside, format }: { beside: BesideOf<"no_fit">; format: Formatter }) {
  const { data: hours } = useQuery(
    canHappenQuery(beside.item_id, new Date().toISOString().slice(0, DATE)),
  );
  const after = beside.after.map(({ title, starts_at: at }): [string, string] => [
    "After",
    at ? `${title}, ${shortWhen(format, at)}` : title,
  ]);
  const why = whyFull(format, beside);
  return (
    <>
      <Part title="The task">
        <Facts
          rows={[
            ["Due", format.shortDay(`${beside.due}T12:00:00`)],
            ["Takes", length(beside.minutes)],
            ...after.slice(0, 1),
            ["Project", beside.project ?? "On its own"],
            ...(hours ? [["Can happen", hoursFact(format, hours)] as [string, string]] : []),
          ]}
        />
      </Part>
      {why && (
        <Part title="Why it is full">
          <p>{why}</p>
        </Part>
      )}
    </>
  );
}

function Moves({ beside, format }: { beside: BesideOf<"moves">; format: Formatter }) {
  const moving = beside.moves.filter((move) => move.now_starts_at);
  const staying = beside.moves.filter((move) => !move.now_starts_at);
  const list = (moves: typeof moving) => (
    <Lines>
      {moves.map((move) => {
        const was = move.was_starts_at && shortWhen(format, move.was_starts_at);
        const now = move.now_starts_at && shortWhen(format, move.now_starts_at);
        return (
          <Line
            key={`${move.item_id}:${was ?? ""}:${now ?? ""}`}
            main={move.title}
            end={
              <span className="small muted num">
                {was && now ? `${was} → ${now}` : (now ?? was ?? "")}
              </span>
            }
          />
        );
      })}
    </Lines>
  );
  return (
    <>
      {moving.length > 0 && <Part title="What would change">{list(moving)}</Part>}
      {staying.length > 0 && <Part title="No other time this week">{list(staying)}</Part>}
    </>
  );
}

function PutOff({ beside, format }: { beside: BesideOf<"put_off">; format: Formatter }) {
  return (
    <Part title="What happened">
      <Lines>
        {beside.times.map(({ starts_at: at, event_there: taken }) => (
          <Line
            key={at}
            main={taken ? "Planned, something else was there" : "Planned, not done"}
            end={<span className="small muted num">{format.when(at)}</span>}
          />
        ))}
      </Lines>
    </Part>
  );
}

/** Beside the card open, when it is about the plan. */
export function PlanAside({ card }: { card: Card }) {
  const format = useFormat();
  const noFit = besideOf(card, "no_fit");
  const moves = besideOf(card, "moves");
  const putOff = besideOf(card, "put_off");
  if (!noFit && !moves && !putOff) return null;
  return (
    <aside className="inbox-aside">
      {noFit && <NoFit beside={noFit} format={format} />}
      {moves && <Moves beside={moves} format={format} />}
      {putOff && <PutOff beside={putOff} format={format} />}
    </aside>
  );
}
