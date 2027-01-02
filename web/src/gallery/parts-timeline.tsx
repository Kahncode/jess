// The gallery's timeline: what comes after what, how far each can slip, and every mark there is.

import { Timeline, TimelineLegend, type TimelineProps } from "@/components/timeline";
import { Part } from "@/gallery/frame";

const row = { kind: "planned" as const, said: "", when: "", after: [] };
const TIMELINE: Omit<TimelineProps, "onOpen"> = {
  days: 35,
  today: 1.4,
  ticks: ["14/12", "21/12", "28/12", "04/01", "11/01"].map((label, i) => ({ at: 7 * i, label })),
  current: "book",
  groups: [
    {
      id: "boiler",
      title: "Boiler",
      due: 24,
      opens: true,
      rows: [
        { ...row, id: "quotes", title: "Get quotes", kind: "done", from: 0.4, to: 1.3 },
        { ...row, id: "compare", title: "Compare", kind: "active", from: 1, to: 3, late: 9 },
        { ...row, id: "landlord", title: "Ask the landlord", kind: "waiting", from: 1, to: 6 },
        {
          ...row,
          id: "book",
          title: "Book the installer",
          from: 9,
          to: 10.5,
          late: 11.5,
          tight: true,
          due: 11,
          after: ["compare", "landlord"],
        },
        { ...row, id: "visit", title: "Visit", from: 21, to: 22, day: true, after: ["book"] },
        { ...row, id: "pay", title: "Pay", from: 40, to: 41, when: "Sat 23/01" },
      ],
    },
  ],
};

export function Timelines() {
  return (
    <Part name="Timeline: what comes after what, and how far each can slip">
      <div className="card">
        <Timeline {...TIMELINE} onOpen={() => undefined} />
        <TimelineLegend />
      </div>
    </Part>
  );
}
