// Your day (daily-1-today.js): what is planned, your events and the travel in order, the next task circled; ticking,
// and adding a task. All done: the day is finished, the one big moment.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Icon } from "@/components/icon";
import { ItemRow, Travel } from "@/components/item";
import { DayFinished, Progress } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { circleNext } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";
import { FinishQuestion } from "@/routes/projects/page/finish-question";
import { KIND_WORD } from "@/routes/projects/page/more";
import { dayName } from "@/routes/week/words";
import { useFormat } from "@/shell/format";
import type { EventRow, Row } from "./arrange";
import type { DayTask } from "./data";
import { useAddToDay, useTicks } from "./use-ticks";
import type { TodayState } from "./use-today";

function Event({ row }: { row: EventRow }) {
  return (
    <div className="day-event" role="listitem">
      <Icon name="cal" />
      <span className="num muted">{row.time}</span>
      <span>
        {row.name}
        {row.note && (
          <>
            <br />
            <span className="small muted">{row.note}</span>
          </>
        )}
      </span>
      <span className="small muted num">{row.length}</span>
    </div>
  );
}

interface DayListProps {
  rows: readonly Row[];
  /** Left out when the day can only be read. */
  onToggle?: ((task: DayTask) => void) | undefined;
  ticks: ReturnType<typeof useTicks>;
}

function DayList({ rows, onToggle, ticks }: DayListProps) {
  // Those there when the day opened: one added since is written in
  const [first] = useState(() => new Set(rows.map((row) => row.id)));
  const { finish } = ticks;
  const states = rows.map((row) => `${row.id} ${String(row.kind === "task" && row.task.done)}`);
  const { ref } = useDrawn<HTMLDivElement, string>(states.join(), (marks, list) => {
    circleNext(marks, list);
  });
  const asking = rows.find((row) => row.kind === "task" && row.task.item_id === finish.asking?.id);
  return (
    <div ref={ref} className="items" role="list" aria-label="Your day">
      {rows.flatMap((row) => {
        if (row.kind === "event") return [<Event key={row.id} row={row} />];
        if (row.kind === "trip")
          return [
            <div key={row.id} role="listitem">
              <Travel time={row.time} text={row.text} />
            </div>,
          ];
        const { task, time, note, length } = row;
        const state = task.done ? "done" : "open";
        const item = { id: row.id, name: task.title, time, note, length, state } as const;
        return [
          <ItemRow
            key={row.id}
            item={item}
            added={!first.has(row.id)}
            onToggle={
              onToggle &&
              (() => {
                onToggle(task);
              })
            }
          />,
          row === asking && finish.asking && (
            <div key={`${row.id} asking`} role="listitem">
              <FinishQuestion
                open={finish.asking.open}
                word={KIND_WORD[task.preset]}
                finish={finish}
              />
            </div>
          ),
        ];
      })}
    </div>
  );
}

function Add({ day }: { day: string }) {
  const { add, failed, ready } = useAddToDay(day);
  const [title, setTitle] = useState("");
  return (
    <>
      <form
        className="flex gap-2"
        aria-label="Add to today"
        onSubmit={(event) => {
          event.preventDefault();
          if (!title.trim() || !ready) return;
          void add(title.trim());
          setTitle("");
        }}
      >
        <div className="flex-1">
          <Field
            label="Add to today"
            hideLabel
            placeholder="Add to today"
            value={title}
            onChange={(event) => {
              setTitle(event.target.value);
            }}
          />
        </div>
        <Button type="submit" action="add">
          Add
        </Button>
      </form>
      {failed && <Warning>I couldn&apos;t add &quot;{failed}&quot;. Try again.</Warning>}
    </>
  );
}

function Empty() {
  return (
    <p className="muted">
      Nothing planned today.{" "}
      <a className="link" href="/week">
        Open the Week
      </a>
    </p>
  );
}

function Unreadable({ onRetry }: { onRetry: () => void }) {
  return (
    <section className="day-column">
      <h2>Your day</h2>
      <Warning>I can&apos;t show your day just now.</Warning>
      <div>
        <Button action="run" onClick={onRetry}>
          Try again
        </Button>
      </div>
    </section>
  );
}

export function YourDay({ state }: { state: TodayState }) {
  const { today, zone, query, read, rows, finished, readOnly } = state;
  const format = useFormat();
  const ticks = useTicks(today, zone);
  if (!read)
    return query.isError ? <Unreadable onRetry={() => void query.refetch()} /> : <section />;
  const { day, tasks } = read.view;
  const done = tasks.filter((task) => task.done).length;
  // The device's last copy may be of an earlier day: it then says which
  const name = day === today ? "Your day" : dayName(format, day);
  return (
    <section className="day-column" aria-label={name}>
      <DayFinished
        heading={finished && day === today ? "That's everything. Good job." : name}
        finished={finished && day === today}
      />
      {tasks.length > 0 && (
        <Progress
          done={done}
          total={tasks.length}
          words={`${String(done)} of ${String(tasks.length)} done`}
        />
      )}
      {ticks.finish.failed && <Warning>{ticks.finish.failed}</Warning>}
      {rows.length ? (
        <DayList
          key={day}
          rows={rows}
          ticks={ticks}
          onToggle={readOnly ? undefined : (task) => void ticks.toggle(task)}
        />
      ) : (
        day === today && <Empty />
      )}
      {!readOnly && <Add day={today} />}
    </section>
  );
}
