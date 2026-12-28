import { CapturedList } from "@/components/capture";
import { FoundCard } from "@/components/found";
import { CAPTURED } from "@/gallery/data";
import { Part } from "@/gallery/frame";

const ignore = () => undefined;

/** What Jess made of a note, and what was found in a file or a thread. */
export function NoteParts() {
  return (
    <Part name="What a note became: added at once, or found in outside material">
      <CapturedList title="Added" things={CAPTURED} onChange={ignore} onUndoAll={ignore} />
      <FoundCard groups={[{ id: "all", things: CAPTURED }]} onKeep={ignore} onDiscard={ignore} />
      <FoundCard
        title='Keep these from "Next quarter"?'
        note="Nothing is added until you say so."
        groups={CAPTURED.map((thing, i) => ({
          id: thing.id,
          label: `Project ${String(i + 1)}`,
          things: [thing],
        }))}
        discard="Skip all"
        onKeep={ignore}
        onDiscard={ignore}
      />
    </Part>
  );
}
