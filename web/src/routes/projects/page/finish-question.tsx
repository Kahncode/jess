// The question before finishing an item with open items under it (features §3, plan-item-1-more.js).

import { Button } from "@/components/button";
import type { Finish } from "../use-finish";

/** "3 tasks are still open": Drop them, or Keep the project open, which writes nothing. */
export function FinishQuestion({
  open,
  word,
  finish,
}: {
  open: number;
  word: string;
  finish: Finish;
}) {
  return (
    <div className="card decision" role="group" aria-label="Finishing">
      <div>
        <h3>{open === 1 ? "1 task is still open" : `${String(open)} tasks are still open`}</h3>
        <p className="muted">Finishing the {word} means nobody does them.</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button action="delete" onClick={() => void finish.dropThem()}>
          Drop them
        </Button>
        <Button action="confirm" onClick={finish.keep}>
          Keep the {word} open
        </Button>
      </div>
    </div>
  );
}
