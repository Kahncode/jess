// What a step of the onboarding is (features §4b): everything a milestone gives to add one, in one entry of
// `SETUP_STEPS` (steps.ts). The wizard, the Settings list and the Inbox's card read it; none of them names a step.

import type { QueryKey, UseQueryOptions } from "@tanstack/react-query";
import { createContext, type ComponentType, type SubmitEvent, useContext, useState } from "react";

/** How a step knows it is done: a query of the API, and what in its data says so. Read on any device. */
export interface DoneWhen {
  query: UseQueryOptions;
  is: (data: unknown) => boolean;
}

/** Done when `is` says so of the query's data. */
export function doneWhen<T, K extends QueryKey>(
  query: UseQueryOptions<T, Error, T, K>,
  is: (data: T) => boolean,
): DoneWhen {
  return {
    query: query as unknown as UseQueryOptions,
    is: (data) => is(data as T),
  };
}

export interface SetupStep {
  /** Stable: stored with what you skipped, and its address, /setup/<id>. Never rename it. */
  id: string;
  /**
   * Its place among the others, in the order of features §4b: sign in 10, about you 20, recovery kit 30, models 35,
   * what to help with 40, calendars and mail 50, windows 60, brain dump 70, first plan 80, routines 90, trust 100, browse from home 105, last things 110.
   */
  order: number;
  /** Its name in Settings, You. */
  title: string;
  /** How it knows it is done. Without one, it is done once you are signed in: signing in itself. */
  done: DoneWhen | null;
  /** Who it is for, when not everyone: it isn't in the wizard, the count nor Settings until the data says so. */
  when?: DoneWhen;
  /** Skip, with its words when not "Skip for now" and a note beside it; `false` when it can't be skipped. */
  skip: false | { label?: string; note?: string };
  /** Jess's words and the card, then `<StepEnd>`: the wizard gives the count, Skip and Back around it. */
  screen: ComponentType;
  /** Shown without a session: signing in alone. */
  open?: boolean;
  /** As wide as a week, for one drawn on it. */
  wide?: boolean;
  /**
   * The Inbox card's question and line when a release adds the step after you finished; `false` for a step that has a
   * card of its own.
   */
  news?: false | { title: string; line?: string };
}

/** A feature worth trying, which a release marks: one Inbox card once you finished, "Set it up" opening its step. */
export interface Feature {
  /** Stable: stored as `feature:<id>` once its card was raised. */
  id: string;
  title: string;
  line?: string;
  /** The step that sets it up. */
  step: string;
  /** Who it is for, when not everyone: its card waits until the data says so. */
  when?: DoneWhen;
}

/** What the wizard gives the step it shows: going on, skipping, going back. */
export interface StepFlow {
  step: SetupStep;
  /** On to the next step, or out of the wizard after the last. */
  next: () => void;
  /** Skip for now, then on. Null when it can't be skipped. */
  skip: (() => void) | null;
  back: (() => void) | null;
}

export const StepContext = createContext<StepFlow | null>(null);

export function useStep(): StepFlow {
  const flow = useContext(StepContext);
  if (!flow) throw new Error("A step's screen is shown by the wizard");
  return flow;
}

/** Thrown by a step's `send` to stay on the step, saying why. */
export class StepRefused extends Error {}

/**
 * A step's form: `send` writes it, then the wizard goes on; a refusal is said in `refused`, in the words of a
 * `StepRefused` or of `refusal`, and a press while it is on its way does nothing.
 */
export function useStepSubmit(send: () => Promise<unknown>, refusal: (error: unknown) => string) {
  const { next } = useStep();
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setRefused("");
    send()
      .then(next)
      .catch((error: unknown) => {
        setRefused(error instanceof StepRefused ? error.message : refusal(error));
      })
      .finally(() => {
        setBusy(false);
      });
  };
  return { submit, busy, refused };
}
