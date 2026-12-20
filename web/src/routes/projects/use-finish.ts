// Finishing (features §3): an item with open items under it asks first, "3 tasks are still open", with Drop them or
// Keep the project open, which writes nothing. Ticking a finished task opens it again.

import { useState } from "react";

import { type Item } from "./data";
import { openItems, useItemWrites } from "./writes";

export interface Asking {
  id: string;
  /** How many items under it are open. */
  open: number;
}

const FAILED = "That didn't go through. Try again.";

export function useFinish() {
  const writes = useItemWrites();
  const [asking, setAsking] = useState<Asking | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  /** Finish it; `onAsk` once it asks first. */
  const finish = async (id: string, onAsk?: () => void) => {
    setFailed(null);
    try {
      await writes.complete(id);
    } catch (error) {
      const open = openItems(error);
      if (open === null) {
        setFailed(FAILED);
        return;
      }
      setAsking({ id, open });
      onAsk?.();
    }
  };

  const toggle = async (item: Pick<Item, "id" | "status">, onAsk?: () => void) => {
    if (item.status !== "done") {
      await finish(item.id, onAsk);
      return;
    }
    setFailed(null);
    await writes.reopen(item.id).catch(() => {
      setFailed(FAILED);
    });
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
