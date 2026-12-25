import { useState } from "react";

import { type WindowBlock, type WindowLook, WindowsWeek } from "@/components/windows-week";
import { Part } from "@/gallery/frame";
import { type Range, timeText } from "@/lib/hours";

const ignore = () => undefined;
const SHOWN: Range = { from: 8 * 60, to: 22 * 60 };
const NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const block = (
  day: number,
  name: string,
  look: WindowLook,
  from: number,
  to: number,
): WindowBlock => ({
  id: `${name} ${String(day)}`,
  name,
  look,
  from: from * 60,
  to: to * 60,
  room: SHOWN,
});

function blocks(day: number): WindowBlock[] {
  if (day > 4) return [block(day, "Personal", "dashed", 10, 20)];
  return [
    block(day, "Work", "plain", 9, 18),
    ...(day % 2 ? [] : [block(day, "Deep work", "accent", 9, 11.5)]),
    ...(day < 2 ? [block(day, "Client A", "plain", 9, 18)] : []),
    ...(day === 3 ? [block(day, "Lunch", "accent", 12.5, 13)] : []),
    block(day, "Personal", "dashed", 18.5, 21.5),
  ];
}

const DAYS = NAMES.map((name, day) => ({ day, name, label: name, blocks: blocks(day) }));
const DRAWN = {
  shown: SHOWN,
  hour: (hour: number) => timeText(hour * 60),
  times: (range: Range) => `${timeText(range.from)} to ${timeText(range.to)}`,
  onChange: ignore,
  onRemove: ignore,
};

/** The windows editor's week, with windows at the same time, and one day of it. */
export function Windows() {
  const [open, setOpen] = useState("Work 4");
  return (
    <Part name="Your windows: drag one to move it, its lower edge to resize it; at the same time, each name stays readable">
      <div className="overflow-x-auto">
        <div className="min-w-[760px]">
          <WindowsWeek {...DRAWN} days={DAYS} open={open} onOpen={setOpen} />
        </div>
      </div>
      <div className="max-w-[375px]">
        <WindowsWeek {...DRAWN} days={DAYS.slice(0, 1)} onOpen={ignore} />
      </div>
    </Part>
  );
}
