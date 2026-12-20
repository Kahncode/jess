import { useLayoutEffect, useRef } from "react";

import { Icon } from "@/components/icon";
import { tally } from "@/pencil/draw";
import { doodle, drawVoice, finishDay, moveTime, rubOut } from "@/pencil/moments";
import { useDrawn, useMarks } from "@/pencil/use-marks";

/** Progress: tally marks beside the count, faint for what is left. Never a shaded bar. */
export function Progress({ done, total, words }: { done: number; total: number; words: string }) {
  const { ref } = useDrawn<HTMLDivElement, string>(
    `${String(done)}/${String(total)}`,
    (marks, host) => {
      tally(marks, host, done, total);
    },
  );
  return (
    <div className="progress flex min-h-6 items-center gap-4">
      <div ref={ref} className="tally" aria-hidden="true" />
      <span className="small muted num" role="status">
        {words}
      </span>
    </div>
  );
}

/** Jess is working: a doodle in place of a spinner, for as long as it takes. */
export function Working({ words }: { words: string }) {
  const ref = useRef<SVGSVGElement>(null);
  const marks = useMarks();
  useLayoutEffect(() => {
    if (ref.current) doodle(marks, ref.current);
    const svg = ref.current;
    return () => {
      marks.clear();
      svg?.replaceChildren();
    };
  }, [marks]);
  return (
    <div className="working flex items-center gap-3" role="status">
      <svg ref={ref} className="pencil in-flow" width="140" height="34" aria-hidden="true" />
      <span className="muted">{words}</span>
    </div>
  );
}

/** Listening: the pencil draws your voice. `level()` gives its loudness now, 0 to 1. */
export function Listening({ level, label }: { level: () => number; label: string }) {
  const ref = useRef<SVGSVGElement>(null);
  const marks = useMarks();
  useLayoutEffect(() => {
    if (ref.current) drawVoice(marks, ref.current, level);
    const svg = ref.current;
    return () => {
      marks.clear();
      svg?.replaceChildren();
    };
  }, [marks, level]);
  return (
    <div className="field listening" role="status" aria-label={label}>
      <svg ref={ref} className="pencil in-flow w-0 min-w-0 h-8 flex-1" aria-hidden="true" />
      <Icon name="mic" />
    </div>
  );
}

/** Moving: the old time is struck and an arrow leads to the new one. Drawn when `to` changes. */
export function MovedTime({ from, to }: { from: string; to: string }) {
  const { ref } = useDrawn<HTMLSpanElement, string>(to, (marks, host, was) => {
    const [old, gap, now] = [...host.children] as HTMLElement[];
    if (was === undefined || !old || !gap || !now) return;
    void moveTime(marks, host, old, gap, now);
  });
  return (
    <span ref={ref} className="moved relative inline-flex items-center">
      <span className="muted num">{from}</span>
      <span className="mx-2 inline-block h-6 w-[52px]">
        <span className="sr-only">moved to</span>
      </span>
      <b className="num">{to}</b>
    </span>
  );
}

/** The day is finished: two lines under the heading and a burst over it, the one big moment. */
export function DayFinished({ heading, finished }: { heading: string; finished: boolean }) {
  const { ref } = useDrawn<HTMLDivElement, boolean>(finished, (marks, host, was) => {
    const title = host.querySelector("h2");
    if (finished && title) finishDay(marks, host, title);
    else if (!finished && was) rubOut(marks, host);
  });
  return (
    <div ref={ref} className="day-finished relative">
      <h2 className="w-max max-w-full">{heading}</h2>
    </div>
  );
}
