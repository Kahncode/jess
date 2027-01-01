import { useState } from "react";

import type { FoundGroup } from "@/components/found";
import { type LeftOut, PartCard } from "@/components/part-card";
import { Part } from "@/gallery/frame";

const ignore = () => undefined;

type Row = [name: string, became: string];
const rows = (from: string, all: Row[]) =>
  all.map(([name, became]) => ({ id: `${from}:${name}`, name, became }));

interface Shown {
  title: string;
  why: string;
  keep: (kept: number) => string;
  groups: FoundGroup[];
  leftOut: LeftOut[];
}

const TASKS: Shown = {
  title: "Add these 4 tasks?",
  why: "The open ones, with their dates and steps.",
  keep: (kept) => `Add ${String(kept)}`,
  groups: [
    {
      id: "home",
      label: "Home repairs",
      things: rows("home", [
        ["Compare boiler quotes", "Due Fri 08/01"],
        ["Fix the garden gate", "2 steps"],
      ]),
    },
    {
      id: "work",
      label: "Northwind workshop",
      things: rows("work", [
        ["Print the handouts", "Due Mon 11/01"],
        ["Send the monthly report", "The 1st of each month"],
      ]),
    },
  ],
  leftOut: [
    ...rows("out", [["Test task", "It looks like a test"]]),
    { id: "scan", name: "scan.png", became: "I can't read any words in this file", nothing: true },
  ],
};

const NOTES: Shown = {
  title: "Add these 3 pages to the Brain?",
  why: "Your words stay as you wrote them. I only moved, merged and linked.",
  keep: (kept) => `Add ${String(kept)}`,
  groups: [
    {
      id: "merged",
      label: "Merged",
      things: rows("merged", [["Marta", "4 notes, now on one page"]]),
    },
    {
      id: "same",
      label: "As they are",
      things: rows("same", [
        ["Workshop, what worked last time", "In Notes, linked to Northwind workshop"],
        ["House, measurements", "In Notes, linked to Home repairs"],
      ]),
    },
  ],
  leftOut: rows("empty", [["Untitled 3", "Empty"]]),
};

const ROUTINE: Shown = {
  title: "Bring your price watch over?",
  why: "A job, 2 scripts and a skill in your old assistant.",
  keep: () => "Bring it over",
  groups: [
    {
      id: "becomes",
      label: "What it becomes",
      things: rows("becomes", [
        ["Watch 2 prices, every day at 09:00", "A routine. Off until you saw it run once"],
        ["Read the price on a page", "A script. I write my own from your 2, and test it"],
      ]),
    },
  ],
  leftOut: rows("skill", [["How to compare products", "A skill. I do this already"]]),
};

const LONG: Shown = {
  title: "Add these 400 tasks?",
  why: "A long part shows a few, and draws only what is in view.",
  keep: (kept) => `Add ${String(kept)}`,
  groups: [
    {
      id: "long",
      things: rows(
        "long",
        Array.from({ length: 400 }, (_, i): Row => [`Task ${String(i + 1)}`, "It is open there"]),
      ),
    },
  ],
  leftOut: [],
};

function One({ shown }: { shown: Shown }) {
  const { groups, leftOut, keep, ...words } = shown;
  const [out, setOut] = useState<ReadonlySet<string>>(new Set(leftOut.map(({ id }) => id)));
  const all = groups.reduce((sum, { things }) => sum + things.length, leftOut.length);
  return (
    <PartCard
      {...words}
      groups={groups}
      leftOut={leftOut}
      out={out}
      keep={keep(all - out.size)}
      onToggle={(id, isOut) => {
        setOut((was) => new Set(isOut ? [...was, id] : [...was].filter((each) => each !== id)));
      }}
      onKeep={ignore}
      onSkip={ignore}
    />
  );
}

/** A part of what you bring from elsewhere, of each kind, and a long one. */
export function ImportParts() {
  return (
    <Part name="A part of what you bring over: tasks, notes, a routine, and 400 things">
      {[TASKS, NOTES, ROUTINE, LONG].map((shown) => (
        <One key={shown.title} shown={shown} />
      ))}
    </Part>
  );
}
