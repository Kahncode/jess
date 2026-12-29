// Where you are in the weekly review, and going on: what a part settles is sent before the next one shows. Jess keeps
// your place, so leaving anywhere and coming back shows the same part.

import { useEffect, useRef, useState } from "react";

import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { pressText } from "@/routes/week/plan/words";
import { type Review, useReviewWrites } from "./data";
import { useSuggestionTicks } from "./use-ticks";
import { calledOf, isShown } from "./words";

const PLAN = "review.plan";
const OBJECTIVES = "review.objectives";

/** The part you go to takes the focus, at its title. */
function useFocusOnwards(at: string | undefined) {
  const page = useRef<HTMLDivElement>(null);
  const goes = useRef(false);
  useEffect(() => {
    if (!goes.current) return;
    goes.current = false;
    page.current?.querySelector<HTMLElement>("h2[tabindex]")?.focus();
  }, [at]);
  return {
    page,
    onGo: () => {
      goes.current = true;
    },
  };
}

export function useReview(review: Review, onFinished: () => void) {
  const format = useFormat();
  const now = useNow();
  const writes = useReviewWrites(review.id);
  const ticks = useSuggestionTicks(review.id);
  const parts = review.parts.filter((part) => isShown(review, part));
  // One that has nothing to say any more isn't there: the first is
  const at = Math.max(
    0,
    parts.findIndex(({ id }) => id === review.at_part_id),
  );
  const part = parts[at];
  const next = parts[at + 1];
  const { page, onGo } = useFocusOnwards(part?.id);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  const goTo = (id: string) => {
    setFailed(null);
    if (id !== part?.id) onGo();
    // Kept on this device at once: a place Jess couldn't note is only lost to your other devices
    writes.stopAt(id).catch(() => undefined);
  };
  /** Whether it went through; why it didn't is said. */
  const tried = async (send: () => Promise<unknown>) => {
    setBusy(true);
    setFailed(null);
    try {
      await send();
      return true;
    } catch (error) {
      setFailed(pressText(error));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const settle = async () => {
    const ids = review.next_week.suggestions.map(({ item }) => item.id);
    if (part?.kind !== OBJECTIVES || !ids.length) return;
    await writes.keep(
      ids.filter(ticks.isOn),
      ids.filter((id) => !ticks.isOn(id)),
    );
    ticks.clear();
  };
  const plan = () => tried(writes.plan);
  const goOn = async () => {
    if (!(await tried(settle))) return;
    if (!next) {
      if (await tried(writes.finish)) onFinished();
      return;
    }
    goTo(next.id);
    // Coming back to it isn't asking for it again: this is
    if (next.kind === PLAN) await plan();
  };
  return {
    called: calledOf(format, review, now),
    writes,
    ticks,
    parts,
    at,
    part,
    next,
    page,
    busy,
    failed,
    goTo,
    goOn,
    plan,
    plansNext: next?.kind === PLAN,
  };
}

export type ReviewState = ReturnType<typeof useReview>;
