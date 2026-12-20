import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { type Item, ItemList } from "@/components/item";
import { DayFinished, Progress } from "@/components/progress";
import { DAY } from "@/gallery/data";
import { toggle } from "@/gallery/state";

/** Adding something: it goes at the end, not planned yet. */
function AddForm({ onAdd }: { onAdd: (name: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form
      className="flex gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (text.trim()) onAdd(text.trim());
        setText("");
      }}
    >
      <div className="flex-1">
        <Field
          label="Add something"
          hideLabel
          placeholder="Add something"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
          }}
        />
      </div>
      <Button type="submit" action="add">
        Add
      </Button>
    </form>
  );
}

const added = (name: string): Item => ({
  id: crypto.randomUUID(),
  time: "Later",
  name,
  note: "Not planned yet",
  state: "open",
});
const drop = (items: Item[], id: string): Item[] =>
  items.map((item) => (item.id === id ? { ...item, state: "dropped" } : item));

/** Your day, working: tick and untick, add something, drop it, finish the day. Each tap shows at once. */
export function YourDay() {
  const [items, setItems] = useState<Item[]>(DAY);
  const live = items.filter((item) => item.state !== "dropped");
  const done = live.filter((item) => item.state === "done").length;
  const finished = live.length > 0 && done === live.length;
  const last = live.at(-1);
  return (
    <div className="card max-w-[560px]">
      <DayFinished
        heading={finished ? "That's everything. Good job." : "Your day"}
        finished={finished}
      />
      <Progress
        done={done}
        total={live.length}
        words={`${String(done)} of ${String(live.length)} done`}
      />
      <ItemList
        label="Your day"
        items={items}
        nextUp
        onToggle={(id) => {
          setItems(toggle(items, id));
        }}
        onGone={(id) => {
          setItems((now) => now.filter((item) => item.id !== id));
        }}
      />
      <AddForm
        onAdd={(name) => {
          setItems([...items, added(name)]);
        }}
      />
      {last && (
        <div>
          <Button
            small
            action="delete"
            onClick={() => {
              setItems(drop(items, last.id));
            }}
          >
            Drop &quot;{last.name}&quot;
          </Button>
        </div>
      )}
    </div>
  );
}
