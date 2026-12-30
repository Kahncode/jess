// The evening wrap, in the place of Today from its time to the end of the day (daily-1-today.js, "Evening wrap"): its
// questions, what slipped, what got done, the messages to send, tomorrow and your own parts.

import { useQuery } from "@tanstack/react-query";

import { Markdown } from "@/components/markdown";
import { usePhone } from "@/lib/phone";
import { written } from "@/lib/markers";
import type { Shown } from "@/routes/inbox/data";
import { isHandOff, isMailDraft } from "@/routes/inbox/mail-data";
import type { RoutineRun, ShownPart } from "@/routes/routines/runs";
import { addDays } from "@/routes/week/data";
import { useFormat } from "@/shell/format";
import { Listen } from "@/shell/listen";
import { Answers } from "./answers";
import { otherDayQuery } from "./data";
import { Tomorrow } from "./parts";
import { PartRows, RoutinePart } from "./routine-part";
import { isThere, partOf, toRead } from "./routine-rows";
import { slippedQuery } from "./slipped";
import { dayOfRun } from "./use-brief";
import type { TodayState } from "./use-today";
import { dateLine, wrapTitle } from "./words";
import { SendList } from "./wrap-send";
import { DoneToday, SlippedList } from "./wrap-tasks";

const PLACED = new Set([
  "wrap.questions",
  "wrap.slipped",
  "wrap.done",
  "wrap.send_list",
  "wrap.tomorrow",
]);
// Said by the rows of the day itself
const IN_THE_DAY = new Set(["First", "At any time"]);

const rowsOf = (run: RoutineRun, kind: string) => partOf(run, kind)?.rows ?? [];

/** The day as it stands: what was done since the wrap came has moved on. */
function useTasks(run: RoutineRun, readOnly: boolean) {
  const day = dayOfRun(useFormat(), run);
  const there = partOf(run, "wrap.slipped")?.state === "shown";
  const { data } = useQuery({ ...slippedQuery(day), enabled: there && !readOnly });
  const slipped = data?.tasks.filter((task) => !task.done);
  const since = data?.tasks.filter((task) => task.done) ?? [];
  const done = rowsOf(run, "wrap.done");
  const known = new Set(done.map(({ link }) => link?.id));
  const late = since.filter(({ item_id: id }) => !known.has(id));
  return {
    day,
    slipped,
    late,
    count: {
      done: done.length + late.length,
      slipped: slipped?.length ?? rowsOf(run, "wrap.slipped").filter(({ link }) => link).length,
    },
  };
}

/** What must be answered: the questions it came with, and what needs you today. What you send is in its own list. */
function questionsOf(run: RoutineRun, cards: readonly Shown[]) {
  const ids = new Set(rowsOf(run, "wrap.questions").map(({ link }) => link?.id));
  const own = new Set(run.parts.map((part) => part.decision_id));
  return cards.filter(
    ({ card, group }) =>
      (group === "today" || ids.has(card.id)) &&
      !own.has(card.id) &&
      !isHandOff(card) &&
      !isMailDraft(card),
  );
}

function TomorrowPart({ part, state, day }: { part: ShownPart; state: TodayState; day: string }) {
  const { data } = useQuery({
    ...otherDayQuery(addDays(day, 1), state.zone),
    enabled: !state.offline,
  });
  if (!data) return <RoutinePart runId="" part={part} cards={[]} readOnly={state.readOnly} />;
  const rest = part.rows.filter(({ note }) => !IN_THE_DAY.has(note ?? ""));
  return (
    <Tomorrow view={data.view}>
      {rest.length > 0 && <PartRows part={{ ...part, rows: rest }} readOnly={state.readOnly} />}
    </Tomorrow>
  );
}

function Top({ run, count }: { run: RoutineRun; count: { done: number; slipped: number } }) {
  const format = useFormat();
  const when = `${dateLine(format, format.dayKey(run.ran_at))}, ${format.time(run.ran_at)}`;
  const title = wrapTitle(count);
  const text = toRead(format, run.lines, run.parts.filter(isThere));
  return (
    <div className="today-head">
      <div>
        <h1 tabIndex={-1}>{title ?? "Your evening wrap"}</h1>
        <p className="muted">{title ? `${when}. Your evening wrap.` : `${when}.`}</p>
      </div>
      <Listen id={`routine ${run.run_id}`} text={text} what="your evening wrap" />
    </div>
  );
}

export function Wrap({ run, state }: { run: RoutineRun; state: TodayState }) {
  const format = useFormat();
  const phone = usePhone();
  const { readOnly } = state;
  const tasks = useTasks(run, state.offline);
  const waiting = questionsOf(run, state.cards);
  const others = run.parts.filter((part) => !PLACED.has(part.kind ?? "") && isThere(part));
  const [asItWas, ahead] = [partOf(run, "wrap.slipped"), partOf(run, "wrap.tomorrow")];
  const questions = <Answers cards={waiting} />;
  const slipped = tasks.slipped ? (
    <SlippedList tasks={tasks.slipped} zone={state.zone} readOnly={readOnly} />
  ) : (
    asItWas &&
    isThere(asItWas) && <RoutinePart runId={run.run_id} part={asItWas} cards={[]} readOnly />
  );
  const done = <DoneToday rows={rowsOf(run, "wrap.done")} late={tasks.late} readOnly={readOnly} />;
  const toSend = (
    <SendList rows={rowsOf(run, "wrap.send_list")} cards={state.cards} readOnly={readOnly} />
  );
  const tomorrow = ahead && isThere(ahead) && (
    <TomorrowPart part={ahead} state={state} day={tasks.day} />
  );
  const own = others.map((part) => (
    <RoutinePart
      key={part.id}
      runId={run.run_id}
      part={part}
      cards={state.cards}
      readOnly={readOnly}
    />
  ));
  const lines = run.lines?.length ? run.lines.join(" ") : "";
  return (
    <>
      <Top run={run} count={tasks.count} />
      {lines && <Markdown className="brief-lines" text={written(format, lines)} />}
      {phone ? (
        <>
          {questions}
          {slipped}
          {done}
          {toSend}
          {tomorrow}
          {own}
        </>
      ) : (
        <div className="today-three">
          <div className="today-stack">
            {questions}
            {slipped}
          </div>
          <div className="today-stack">
            {done}
            {toSend}
          </div>
          <div className="today-stack">
            {tomorrow}
            {own}
          </div>
        </div>
      )}
    </>
  );
}
