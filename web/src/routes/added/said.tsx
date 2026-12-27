// Where what was found was said (daily-1-mail.js, What a thread holds): its groups for the card, the passages beside it,
// and the topics with nothing to do, folded, where one can still be added.

import { Button } from "@/components/button";
import type { FoundGroup } from "@/components/found";
import { Outside } from "@/components/surfaces";
import { byProject, sourcedWords } from "@/routes/added/found-words";
import type { useReviewWrites } from "@/routes/added/use-review";
import { isNothing, type Thing } from "@/routes/added/words";
import { PassageLink } from "@/routes/sources/passage-link";
import { isFile, placeWords, quotedFrom } from "@/routes/sources/words";
import { count } from "@/shell/adding/words";
import { useAround } from "@/shell/adding/use-around";
import { useFormat } from "@/shell/format";

/** What is proposed, as the card shows it. */
export function useFoundGroups(proposed: readonly Thing[]): FoundGroup[] {
  const around = useAround();
  return byProject(proposed, around).map(({ things, ...group }) => ({
    ...group,
    things: things.map((thing) => ({
      id: thing.id,
      name: thing.reading.title,
      became: sourcedWords(thing, around),
      at: thing.passage && (
        <PassageLink passage={thing.passage} about={thing.reading.title}>
          {placeWords(around.format, thing.passage, thing.reading.source?.by)}
        </PassageLink>
      ),
    })),
  }));
}

export const saidTitle = (things: readonly Thing[]) =>
  things.some(({ passage }) => passage && isFile(passage)) ? "From the file" : "From the emails";

/** The words each came from, once each. */
export function Quotes({ things }: { things: readonly Thing[] }) {
  const format = useFormat();
  const said = new Map<string, Thing>();
  for (const thing of things)
    if (thing.passage) said.set(`${thing.passage.segment_id}:${thing.passage.excerpt}`, thing);
  return [...said].map(
    ([key, { passage, reading }]) =>
      passage && (
        <Outside key={key} source={quotedFrom(format, passage, reading.source?.by)}>
          <p className="note-text">{passage.excerpt}</p>
        </Outside>
      ),
  );
}

/** What it read and made nothing of, each with a way to add it all the same. */
export function NothingToDo({
  things,
  writes,
}: {
  things: readonly Thing[];
  writes: ReturnType<typeof useReviewWrites>;
}) {
  const nothing = things.filter((thing) => isNothing(thing) && thing.passage);
  if (!nothing.length) return null;
  return (
    <details className="nothing">
      <summary>{count(nothing.length, "topic")} with nothing to do</summary>
      <div role="list">
        {nothing.map(({ id, reading }) => (
          <div key={id} role="listitem" className="captured">
            <span className="text">{reading.title}</span>
            <Button
              action="add"
              small
              aria-label={`Add it as a task: ${reading.title}`}
              aria-disabled={writes.busy}
              onClick={() => void writes.change(id, { what: "task" })}
            >
              Add it as a task
            </Button>
          </div>
        ))}
      </div>
    </details>
  );
}
