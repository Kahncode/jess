import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { type Item, ItemList } from "@/components/item";
import { DayFinished, Progress } from "@/components/progress";
import { DAY } from "@/gallery/data";
import { toggle } from "@/gallery/state";

/** Your day, working: tick and untick, add something, drop it, finish the day. Each tap shows at once. */
export function YourDay() {
  const [items, setItems] = useState<Item[]>(DAY);
  const [text, setText] = useState("");
  const live = items.filter((item) => item.state !== "dropped");
  const done = live.filter((item) => item.state === "done").length;
  const finished = live.length > 0 && done === live.length;
  return (
    <div className="card max-w-[560px]">
      <DayFinished heading={finished ? "That's everything. Good job." : "Your day"} finished={finished} />
      <Progress done={done} total={live.length} words={`${String(done)} of ${String(live.length)} done`} />
      <ItemList
        label="Your day"
        items={items}
        nextUp
        onToggle={(id) => { setItems(toggle(items, id)); }}
        onGone={(id) => { setItems((now) => now.filter((item) => item.id !== id)); }}
      />
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (!text.trim()) return;
          setItems([...items, { id: crypto.randomUUID(), time: "Later", name: text.trim(), note: "Not planned yet", state: "open" }]);
          setText("");
        }}
      >
        <div className="flex-1">
          <Field label="Add something" hideLabel placeholder="Add something" value={text} onChange={(event) => { setText(event.target.value); }} />
        </div>
        <Button type="submit" action="add">Add</Button>
      </form>
      <div className="flex flex-wrap gap-2">
        {live.slice(-1).map((item) => (
          <Button key={item.id} small action="delete" onClick={() => { setItems(items.map((one) => (one.id === item.id ? { ...one, state: "dropped" } : one))); }}>
            Drop &quot;{item.name}&quot;
          </Button>
        ))}
      </div>
    </div>
  );
}
