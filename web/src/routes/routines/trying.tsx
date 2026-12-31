// Trying a part before it is saved: what it gives, shown under what is typed. It only reads, so nothing changes.

import { Markdown } from "@/components/markdown";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { written } from "@/lib/markers";
import { useFormat } from "@/shell/format";
import type { OwnPart, Tried } from "./data";
import type { Trying } from "./use-try";

function Gave({ result }: { result: Tried }) {
  const format = useFormat();
  if (result.state === "shown")
    return <Markdown className="read" text={written(format, result.text ?? "")} />;
  if (result.state === "nothing") return <p>It had nothing to say this time.</p>;
  if (result.state === "stopped") return <p>It was stopped before the end.</p>;
  const why = result.problem?.startsWith("Stopped: ") ? result.problem : "";
  return <Warning>It didn&apos;t work. {why || "Try it again."}</Warning>;
}

export function TryResult({
  trying: { tried, result, working, refused },
  now,
  answered,
}: {
  trying: Trying;
  /** What is typed now. */
  now: OwnPart;
  answered: boolean;
}) {
  if (refused) return <Warning>{refused}</Warning>;
  return (
    <div className="grid gap-2" aria-live="polite">
      {working && <Working words="Trying it" />}
      {!working && result && (
        <section className="card" aria-label="What it gives">
          <h3>What it gives</h3>
          <Gave result={result} />
          <p className="small muted">
            {tried === JSON.stringify(now) ? "" : "You changed it since. "}
            {answered ? "In the routine we go on from there, in a chat. " : ""}
            Only a try: nothing was kept or changed.
          </p>
        </section>
      )}
    </div>
  );
}
