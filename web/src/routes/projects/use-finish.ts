// Finishing (features §3): an item with open items under it asks first, "3 tasks are still open", with Drop them or
// Keep the project open, which writes nothing. Ticking a finished task opens it again.

import { useState } from "react";

import type { Formatter } from "@/lib/format";
import { useFormat } from "@/shell/format";
import { type Item } from "./data";
import { type Occurrence, whenOf } from "./repeats";
import { openItems, useItemWrites } from "./writes";

export interface Asking {
  id: string;
  /** How many items under it are open. */
  open: number;
}

const FAILED = "That didn't go through. Try again.";

/** A repeating one's line: "Done for Mon 14/12, 08:00". */
function doneLine(format: Formatter, current: Occurrence | null) {
  return current ? () => `Done for ${whenOf(format, current)}` : undefined;
}

export function useFinish() {
  const writes = useItemWrites();
  const format = useFormat();
  const [asking, setAsking] = useState<Asking | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  /** Finish it, or a repeating one's current time; `onAsk` once it asks first. Whether it went through. */
  const finish = async (item: Pick<Item, "id" | "occurrence">, onAsk?: () => void) => {
    setFailed(null);
    try {
      await writes.complete(item.id, false, doneLine(format, item.occurrence));
      return true;
    } catch (error) {
      const open = openItems(error);
      if (open === null) setFailed(FAILED);
      else {
        setAsking({ id: item.id, open });
        onAsk?.();
      }
      return false;
    }
  };

  const toggle = async (item: Pick<Item, "id" | "status" | "occurrence">, onAsk?: () => void) => {
    if (item.status !== "done") return finish(item, onAsk);
    setFailed(null);
    return writes.reopen(item.id).then(
      () => true,
      () => {
        setFailed(FAILED);
        return false;
      },
    );
  };

  /** Finish it, and drop what is open under it. */
  const dropThem = async () => {
    if (!asking) return;
    setAsking(null);
    await writes.complete(asking.id, true).catch(() => {
      setFailed(FAILED);
    });
  };

  const keep = () => {
    setAsking(null);
  };
  return { asking, failed, finish, toggle, dropThem, keep };
}

export type Finish = ReturnType<typeof useFinish>;
