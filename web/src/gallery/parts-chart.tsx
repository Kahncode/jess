// The gallery's goals: a number over time, on its way to a target, on a page and beside a list.

import { MeasureChart } from "@/components/measure-chart";
import { Part } from "@/gallery/frame";
import { Formatter } from "@/lib/format";
import { chartOf } from "@/routes/projects/goals/chart";
import type { Goal } from "@/routes/projects/goals/data";

const reading = (day: string, value: number) => ({
  read_at: `${day}T12:00:00Z`,
  value,
  source: "you" as const,
});

const GOAL: Goal = {
  id: "goal",
  title: "Run 10 km without stopping",
  status: "in_progress",
  starts_on: "2026-10-01",
  ends_on: "2027-06-30",
  measure: {
    name: "Longest run",
    unit: "km",
    start: null,
    method: "asked",
    asked_every: "weekly",
    page: null,
    tool_id: null,
    arguments: null,
    every_min: null,
    cannot_read: null,
    untrusted: false,
  },
  start: 3,
  target: 10,
  value: 6.5,
  should_be: 4.9,
  read_at: "2026-12-13T12:00:00Z",
  going: "on_track",
  nothing_serves: false,
  key_results: [],
  readings: [
    reading("2026-12-13", 6.5),
    reading("2026-11-22", 5),
    reading("2026-11-01", 4.2),
    reading("2026-10-04", 3),
  ],
};

export function MeasureCharts() {
  const format = new Formatter(navigator.language);
  const [wide, narrow] = [chartOf(format, GOAL, false), chartOf(format, GOAL, true)];
  return (
    <Part name="Measure chart: a goal's readings, and the way to its target">
      <div className="card">{wide && <MeasureChart {...wide} />}</div>
      <div className="card max-w-[375px]">{narrow && <MeasureChart {...narrow} />}</div>
    </Part>
  );
}
