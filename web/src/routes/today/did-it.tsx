// "I did it", on a task that slipped, in the brief and the wrap: it finishes it as its tick does.

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { FinishQuestion } from "@/routes/projects/page/finish-question";
import type { useFinish } from "@/routes/projects/use-finish";

export function DidIt({
  id,
  title,
  finish,
}: {
  id: string;
  title: string;
  finish: ReturnType<typeof useFinish>;
}) {
  return (
    <Button
      small
      action="confirm"
      aria-label={`I did it: ${title}`}
      onClick={() => void finish.finish({ id, occurrence: null })}
    >
      I did it
    </Button>
  );
}

/** Why it couldn't be finished, or what it asks first. */
export function Finishing({ finish }: { finish: ReturnType<typeof useFinish> }) {
  return (
    <>
      {finish.failed && <Warning>{finish.failed}</Warning>}
      {finish.asking && <FinishQuestion open={finish.asking.open} word="task" finish={finish} />}
    </>
  );
}
