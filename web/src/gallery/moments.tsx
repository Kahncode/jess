import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { DecisionCard, Option } from "@/components/decision";
import { type Item, ItemList } from "@/components/item";
import { Listening, MovedTime, Progress, DayFinished, Working } from "@/components/progress";
import { DENTIST } from "@/gallery/data";
import { toggle } from "@/gallery/state";

const BANK: Item = {
  id: "bank",
  time: "14:30",
  name: "Call the bank",
  length: "20 min",
  state: "open",
};
const OUTLINE: Item = {
  id: "outline",
  time: "09:00",
  name: "Draft the outline",
  length: "90 min",
  state: "open",
};
const voice = () =>
  Math.max(0.04, Math.abs(Math.sin(Date.now() / 300) * Math.sin(Date.now() / 1100)));

function Ticking({ items: start, nextUp }: { items: Item[]; nextUp?: boolean }) {
  const [items, setItems] = useState(start);
  return (
    <div className="w-[280px]">
      <ItemList
        label="Moment"
        items={items}
        nextUp={nextUp}
        onToggle={(id) => {
          setItems(toggle(items, id));
        }}
      />
    </div>
  );
}

function Adding() {
  const [items, setItems] = useState<Item[]>([OUTLINE]);
  return (
    <div className="grid w-[280px] gap-2">
      <ItemList
        label="Moment"
        items={items}
        onToggle={(id) => {
          setItems(toggle(items, id));
        }}
      />
      {items.length === 1 && (
        <Button
          small
          action="add"
          onClick={() => {
            setItems([
              ...items,
              { id: "lamp", time: "Later", name: "Buy a lamp for the desk", state: "open" },
            ]);
          }}
        >
          Add a lamp
        </Button>
      )}
    </div>
  );
}

function Dropping() {
  const [items, setItems] = useState<Item[]>([
    OUTLINE,
    { id: "old", time: "Later", name: "Sort old bookmarks", state: "open" },
  ]);
  return (
    <div className="grid w-[280px] gap-2">
      <ItemList
        label="Moment"
        items={items}
        onToggle={(id) => {
          setItems(toggle(items, id));
        }}
        onGone={(id) => {
          setItems((now) => now.filter((item) => item.id !== id));
        }}
      />
      {items.length === 2 && (
        <Button
          small
          action="delete"
          onClick={() => {
            setItems(
              items.map((item) => (item.id === "old" ? { ...item, state: "dropped" } : item)),
            );
          }}
        >
          Drop it
        </Button>
      )}
    </div>
  );
}

function Tally() {
  const [done, setDone] = useState(3);
  return (
    <div className="grid gap-2">
      <Progress done={done} total={8} words={`${String(done)} of 8 done`} />
      <div className="flex gap-2">
        <Button
          small
          action="add"
          onClick={() => {
            setDone(Math.min(8, done + 1));
          }}
        >
          One more
        </Button>
        <Button
          small
          action="undo"
          onClick={() => {
            setDone(Math.max(0, done - 1));
          }}
        >
          Undo
        </Button>
      </div>
    </div>
  );
}

function Moving() {
  const [to, setTo] = useState("Thu 14:00");
  return (
    <div className="grid gap-2">
      <MovedTime from="Thu 14:00" to={to} />
      <Button
        small
        action="plan"
        onClick={() => {
          setTo("Sat 10:00");
        }}
      >
        Move to Saturday
      </Button>
    </div>
  );
}

function Finishing() {
  const [finished, setFinished] = useState(false);
  return (
    <div className="grid gap-2">
      <DayFinished
        heading={finished ? "That's everything. Good job." : "Your day"}
        finished={finished}
      />
      <Button
        small
        action={finished ? "undo" : "confirm"}
        onClick={() => {
          setFinished(!finished);
        }}
      >
        {finished ? "Undo" : "Finish the day"}
      </Button>
    </div>
  );
}

/** Every moment of DESIGN.md's Motion table: [name, what happens, the stage to try it on]. */
const MOMENTS: [string, string, () => ReactNode][] = [
  [
    "Done",
    "The tick is drawn, the name is struck, graphite falls. Tick it.",
    () => <Ticking items={[BANK]} />,
  ],
  [
    "Undo",
    "The marks are rubbed out, with crumbs. Tick it, then untick it.",
    () => <Ticking items={[{ ...BANK, state: "done" }]} />,
  ],
  ["Choosing", "The circle is colored in; the old choice is rubbed out.", () => <Choosing />],
  ["Adding", "The line is written in as the list makes room.", () => <Adding />],
  [
    "Jess is working",
    "A doodle in place of a spinner.",
    () => <Working words="Looking for a time" />,
  ],
  ["Progress", "Tally marks beside the count, faint for what is left.", () => <Tally />],
  [
    "Next up",
    "A loop around the next open item's time. Tick the first.",
    () => (
      <Ticking
        items={[{ ...OUTLINE, id: "review", time: "11:00", name: "Review the page" }, BANK]}
        nextUp
      />
    ),
  ],
  ["Answering", "A tick on the answered card, then it folds away.", () => <Answering />],
  ["Moving", "The old time is struck and an arrow leads to the new one.", () => <Moving />],
  ["Dropping", "The name is scribbled out, then the gap closes.", () => <Dropping />],
  [
    "Listening",
    "The pencil draws your voice.",
    () => (
      <div className="w-[280px]">
        <Listening level={voice} label="Listening" />
      </div>
    ),
  ],
  [
    "Day finished",
    "Two lines under it and a burst over it. Once a day at most.",
    () => <Finishing />,
  ],
];

function Answering() {
  const [said, setSaid] = useState<string | null>(null);
  if (said) return <span className="small muted">Answered: {said}</span>;
  return (
    <div className="w-[300px]">
      <DecisionCard
        {...DENTIST}
        decideBy={undefined}
        fold
        onAnswer={() => undefined}
        onDone={setSaid}
      />
    </div>
  );
}

/** A choice that can change: the new one is colored in, the old one rubbed out. */
function Choosing() {
  const [chosen, setChosen] = useState<string | null>(null);
  return (
    <div className="opts w-[260px]" role="group" aria-label="Which day?">
      {["Thursday", "Tuesday"].map((day) => (
        <Option
          key={day}
          choice={{ id: day, label: day }}
          pressed={chosen === day}
          onPress={() => {
            setChosen(chosen === day ? null : day);
          }}
        />
      ))}
    </div>
  );
}

function Moment({ name, text, stage }: { name: string; text: string; stage: () => ReactNode }) {
  const [round, setRound] = useState(0);
  return (
    <div className="card moment content-between" data-moment={name}>
      <div
        className="relative grid min-h-[150px] place-items-center overflow-hidden rounded bg-paper p-3"
        key={round}
      >
        {stage()}
      </div>
      <div>
        <h3>{name}</h3>
        <p className="muted">{text}</p>
      </div>
      <div>
        <Button
          small
          action="repeat"
          onClick={() => {
            setRound(round + 1);
          }}
        >
          Start again
        </Button>
      </div>
    </div>
  );
}

/** The pencil moments, each on its own stage, to try. */
export function Moments() {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(min(340px,100%),1fr))] gap-4">
      {MOMENTS.map(([name, text, stage]) => (
        <Moment key={name} name={name} text={text} stage={stage} />
      ))}
    </div>
  );
}
