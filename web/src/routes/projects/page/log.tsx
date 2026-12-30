// An item's log (features §3): what happened to it, newest first, and your comments. Append-only: a comment is never
// undone or changed.

import { type SubmitEvent, useState } from "react";

import type { Schemas } from "@/api/client";
import { Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { useAssistant } from "@/lib/theme";
import type { Detail } from "../data";
import { statusWord } from "../words";
import { useItemWrites } from "../writes";

type Event = Schemas["EventView"];

function textOf(event: Event): string {
  if (event.kind !== "status") return event.text ?? "";
  return event.to_status ? statusWord(event.to_status) : "";
}

export function LogPart({ item }: { item: Detail }) {
  const writes = useItemWrites();
  const [text, setText] = useState("");
  const [failed, setFailed] = useState(false);
  const add = (event: SubmitEvent) => {
    event.preventDefault();
    const comment = text.trim();
    if (!comment) return;
    setFailed(false);
    writes.comment(item.id, comment).then(
      () => {
        setText((now) => (now === text ? "" : now));
      },
      () => {
        setFailed(true);
      },
    );
  };
  return (
    <section className="p-section" aria-label="Log">
      <h2>Log</h2>
      <form onSubmit={add}>
        <span className="field">
          <input
            aria-label="Write in the log"
            placeholder="Add a comment"
            maxLength={10_000}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
            }}
          />
        </span>
      </form>
      {failed && (
        <Warning>I couldn&apos;t add the comment. It is still in the field: try again.</Warning>
      )}
      <Entries log={item.log} />
    </section>
  );
}

/** Newest first. */
function Entries({ log }: { log: readonly Event[] }) {
  const format = useFormat();
  const { name } = useAssistant();
  const who: Record<Event["actor"], string> = {
    you: "You",
    jess: name,
    system: name,
    agent: "Your other agent",
  };
  return (
    <div>
      {[...log].reverse().map((entry) => (
        <div key={entry.id} className="p-entry">
          <span className="small muted num">
            {who[entry.actor]}, {format.ago(entry.created_at)}
          </span>
          <p>{textOf(entry)}</p>
        </div>
      ))}
    </div>
  );
}
