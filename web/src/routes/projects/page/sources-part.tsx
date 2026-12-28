// Where a task came from, when it came from a file or a thread of emails (features §5b): the words, and the way to them.

import { useQuery } from "@tanstack/react-query";

import { Outside } from "@/components/surfaces";
import { itemSourcesQuery } from "@/routes/sources/data";
import { PassageLink } from "@/routes/sources/passage-link";
import { isFile, quotedFrom } from "@/routes/sources/words";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";

export function SourcesPart({ item }: { item: Detail }) {
  const format = useFormat();
  const { data: passages } = useQuery(itemSourcesQuery(item.id));
  if (!passages?.length) return null;
  return (
    <section className="p-section" aria-label="Where it comes from">
      <h2>Where it comes from</h2>
      {passages.map((passage) => (
        <div key={passage.segment_id} className="sec">
          <Outside source={isFile(passage) ? quotedFrom(format, passage) : passage.name}>
            <p className="note-text">{passage.excerpt}</p>
          </Outside>
          <p className="small">
            <PassageLink passage={passage} about={passage.name}>
              {isFile(passage) ? "Open the passage" : "Open in Gmail"}
            </PassageLink>
          </p>
        </div>
      ))}
    </section>
  );
}
