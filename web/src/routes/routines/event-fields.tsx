// What starts a routine that no time does (jess-automations.js, "A routine of yours"): new mail, a file, a meeting that
// ended, or something you describe, with what and only for whom.

import { useQuery } from "@tanstack/react-query";
import { Field } from "@/components/field";
import { isGoal, isProject, itemsQuery } from "@/routes/projects/data";
import { OPEN } from "@/routes/projects/statuses";
import { statusWord } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import { comingQuery } from "./data";
import { type Findable, Finder } from "./finder";
import { Select } from "./select";
import type { On, TypedEvent, What } from "./starts";

const PICKS: Record<On, string> = {
  new_mail: "New mail",
  file_added: "A file is added",
  meeting_ended: "A meeting ends",
  condition: "Something I describe",
};
const WHATS: Record<Exclude<What, "task_becomes">, string> = {
  task_done: "A task is done",
  task_changes: "A task changes",
  event_ends: "An event ends",
  event_changes: "An event changes",
  replied: "Someone answers an email",
};
const WHO_LENGTH = 200;

interface EventProps {
  typed: TypedEvent;
  onType: (typed: TypedEvent) => void;
}

/** Only from or with someone, or the people of a project. */
function OnlyFor({ typed, onType }: EventProps) {
  const { data: items } = useQuery(itemsQuery(false));
  const projects = (items ?? []).filter(
    (item) => isProject(item) && (OPEN.includes(item.status) || item.id === typed.project),
  );
  const gone = typed.project && items && !projects.some(({ id }) => id === typed.project);
  return (
    <div className="flex flex-wrap gap-3">
      <div className="min-w-0 flex-1 basis-[200px]">
        <Field
          label={typed.on === "new_mail" ? "Only from" : "Only with"}
          placeholder="Anyone"
          autoComplete="off"
          maxLength={WHO_LENGTH}
          value={typed.who}
          onChange={(event) => {
            onType({ ...typed, who: event.target.value });
          }}
        />
      </div>
      <Select
        label="Only people of"
        value={typed.project}
        onPick={(project) => {
          onType({ ...typed, project });
        }}
      >
        <option value="">Any project</option>
        {gone && <option value={typed.project}>The project is gone</option>}
        {projects.map(({ id, title }) => (
          <option key={id} value={id}>
            {title}
          </option>
        ))}
      </Select>
    </div>
  );
}

function useTasks(): Findable[] | undefined {
  const { data: items } = useQuery(itemsQuery(false));
  const titles = new Map(items?.map(({ id, title }) => [id, title]));
  return items
    ?.filter((item) => !isGoal(item) && OPEN.includes(item.status))
    .map(({ id, title, parent_id }) => ({
      id,
      title,
      note: parent_id ? titles.get(parent_id) : undefined,
    }));
}

function useComing(): Findable[] | undefined {
  const format = useFormat();
  const { data } = useQuery(comingQuery(format.dayKey(new Date())));
  return data?.events.map(({ id, title, starts_at }) => ({
    id,
    title,
    note: format.when(starts_at),
  }));
}

function WhichTask({ typed, onType }: EventProps) {
  const pick = (about: string) => {
    onType({ ...typed, about });
  };
  return <Finder label="Which task" all={useTasks()} picked={typed.about} onPick={pick} />;
}

function WhichEvent({ typed, onType }: EventProps) {
  const pick = (about: string) => {
    onType({ ...typed, about });
  };
  return <Finder label="Which event" all={useComing()} picked={typed.about} onPick={pick} />;
}

const isTask = (what: What) => what.startsWith("task");

/** What can be chosen. What only a chat can set is there while the routine has it. */
function offeredTo({ condition }: TypedEvent): [What, string][] {
  const all = Object.entries(WHATS) as [What, string][];
  const offered = all.filter(([what]) => what !== "replied" || condition?.kind === "mail.replied");
  const status = condition?.kind === "items.status" ? condition.status : null;
  if (status && status !== "done")
    offered.unshift(["task_becomes", `A task is ${statusWord(status).toLowerCase()}`]);
  return offered;
}

/** Something you describe: what happens, and to which one. */
function Described({ typed, onType }: EventProps) {
  const { what } = typed;
  return (
    <>
      <Select
        label="What happens"
        value={what}
        onPick={(id) => {
          const next = id as What;
          const same = next !== "replied" && what !== "replied" && isTask(next) === isTask(what);
          const held = typed.condition?.kind === "mail.replied" ? typed.condition.thread_id : "";
          const about = same ? typed.about : next === "replied" ? held : "";
          onType({ ...typed, what: next, about });
        }}
      >
        {offeredTo(typed).map(([each, words]) => (
          <option key={each} value={each}>
            {words}
          </option>
        ))}
      </Select>
      {what === "replied" ? (
        <p className="small muted">Ask me in a chat to pick another email.</p>
      ) : isTask(what) ? (
        <WhichTask typed={typed} onType={onType} />
      ) : (
        <WhichEvent typed={typed} onType={onType} />
      )}
    </>
  );
}

export function EventFields({ typed, onType }: EventProps) {
  return (
    <>
      <div className="flex flex-wrap gap-2" role="group" aria-label="What starts it">
        {(Object.keys(PICKS) as On[]).map((on) => (
          <button
            key={on}
            type="button"
            className="pick"
            aria-pressed={typed.on === on}
            onClick={() => {
              onType({ ...typed, on });
            }}
          >
            {PICKS[on]}
          </button>
        ))}
      </div>
      {(typed.on === "new_mail" || typed.on === "meeting_ended") && (
        <OnlyFor typed={typed} onType={onType} />
      )}
      {typed.on === "condition" && <Described typed={typed} onType={onType} />}
      <p className="small muted">Several at once start it once.</p>
    </>
  );
}
