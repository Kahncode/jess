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
  // Once you went to a part here, no refetch moves you off it, even if Jess couldn't note it
  const [here, setHere] = useState<string | null>(null);
  const place = here ?? review.at_part_id;
  // One that has nothing to say any more isn't there: the first is
  const at = Math.max(
    0,
    parts.findIndex(({ id }) => id === place),
  );
  const part = parts[at];
  const next = parts[at + 1];
  const { page, onGo } = useFocusOnwards(part?.id);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  const suggested = review.next_week.suggestions.map(({ item }) => item.id);
  const onObjectives = part?.kind === OBJECTIVES;

  const goTo = (id: string) => {
    setFailed(null);
    if (id !== part?.id) onGo();
    setHere(id);
    // A place Jess couldn't note is only lost to your other devices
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
  /** Keep the ticked suggestions and leave the others, of those you were shown: nothing is chosen unseen. */
  const settle = async () => {
    const ids = onObjectives ? suggested : suggested.filter(ticks.wasShown);
    if (!ids.length) return;
    await writes.keep(
      ids.filter(ticks.isOn),
      ids.filter((id) => !ticks.isOn(id)),
    );
    ticks.clear();
  };
  const plan = () =>
    tried(async () => {
      await settle();
      await writes.plan();
    });
  const goOn = async () => {
    // Past the objectives, or to what counts on them: the plan and the end
    const settles = onObjectives || !next || next.kind === PLAN;
    if (settles && !(await tried(settle))) return;
    if (!next) {
      if (await tried(writes.finish)) onFinished();
      return;
    }
    goTo(next.id);
    // Coming back to it isn't asking for it again: this is
    if (next.kind === PLAN) await tried(writes.plan);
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
    /** Any part, from the list: the suggestions shown wait for the plan or the end. */
    open: (id: string) => {
      if (onObjectives && id !== part.id) ticks.show(suggested);
      goTo(id);
    },
    goOn,
    plan,
    plansNext: next?.kind === PLAN,
  };
}

export type ReviewState = ReturnType<typeof useReview>;
