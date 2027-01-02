// The timeline's two lists: what has no time yet, and, on a phone, each project's items in their order without the
// scale.

import { Dot } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import type { TimedItem } from "./data";
import { type Grouped, kindOf } from "./layout";
import { afterWords, dueWords, roomOf, whenWords } from "./words";

interface Props {
  found: Grouped;
  now: Date;
  onOpen: (id: string) => void;
}

const sentence = (parts: (string | null | undefined)[]) => parts.filter(Boolean).join(". ");

/** What has no time yet: its project, what it comes after and when it is due. */
export function Unplanned({ found, now, onOpen }: Props) {
  const format = useFormat();
  if (!found.unplanned.length) return <p className="muted">Everything has a time.</p>;
  return (
    <ul className="p-unplanned" aria-label="No time yet">
      {found.unplanned.map((item) => (
        <li key={item.id}>
          <button
            type="button"
            data-row={item.id}
            onClick={() => {
              onOpen(item.id);
            }}
          >
            <span>{item.title}</span>{" "}
            <span className="small muted">
              {sentence([
                found.projects.get(item.project_id ?? "")?.title,
                afterWords(item),
                dueWords(format, item, now),
              ])}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Step({ item, now, onOpen }: { item: TimedItem } & Omit<Props, "found">) {
  const format = useFormat();
  const kind = kindOf(item);
  const room = roomOf(format, item, now);
  return (
    <li className="p-step">
      <i className={`p-node ${item.on_date ? "day" : kind}`} aria-hidden="true" />
      <button
        type="button"
        data-row={item.id}
        data-kind={kind}
        onClick={() => {
          onOpen(item.id);
        }}
      >
        <span>{item.title}</span>{" "}
        <span className="small muted num">
          {sentence([whenWords(format, item, now), afterWords(item), dueWords(format, item, now)])}
        </span>{" "}
        {room && (
          <span className={room.tight ? "small p-dot" : "small muted"}>
            {room.tight && <Dot status="soon" />}
            {room.words}
          </span>
        )}
      </button>
    </li>
  );
}

/** On a phone: each project, then its items one under the other. */
export function Steps({ found, now, onOpen }: Props) {
  const format = useFormat();
  return found.groups.map(({ project, rows }) => (
    <section key={project?.id ?? "alone"}>
      <h2>
        {project ? (
          <button
            type="button"
            className="p-projecthead"
            data-row={project.id}
            onClick={() => {
              onOpen(project.id);
            }}
          >
            {project.title}
          </button>
        ) : (
          "On its own"
        )}
      </h2>
      {project?.due && <p className="small muted num">{dueWords(format, project, now)}</p>}
      <ul className="p-steps">
        {rows.map((item) => (
          <Step key={item.id} item={item} now={now} onOpen={onOpen} />
        ))}
      </ul>
    </section>
  ));
}
