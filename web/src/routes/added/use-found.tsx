// What was found and is proposed, as its card shows it: by project, each with the way to where it was said.

import type { FoundGroup } from "@/components/found";
import { byProject, sourcedWords } from "@/routes/added/found-words";
import type { Thing } from "@/routes/added/words";
import { PassageLink } from "@/routes/sources/passage-link";
import { placeWords } from "@/routes/sources/words";
import { useAround } from "@/shell/adding/use-around";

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
