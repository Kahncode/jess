// What you asked Jess to leave alone, as something you never get to (features §11): its page says so, and takes it back.

import { Button } from "@/components/button";
import type { Detail } from "../data";
import type { More } from "./more";

export function LeftAlone({ item, more }: { item: Detail; more: More }) {
  if (!item.left_alone) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="small muted">I leave this alone, as you asked.</span>
      <Button
        small
        action="undo"
        onClick={() => {
          more.run((writes) => writes.bringUpAgain(item.id));
        }}
      >
        Bring it up again
      </Button>
    </div>
  );
}
