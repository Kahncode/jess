// What a setup guide is (features §18c, tech §5.6): the steps you take on someone else's site, the values to bring back,
// then the test of what you made. A definition is plain data, fixed in each release, and `SetupGuide`
// (components/guide.tsx) draws every one. How to add one: docs/guides/frontend-screens.md, Adding a setup guide.

/** A sentence, in parts: text, or a page on someone else's site, linked where the sentence needs it. */
export type Sentence = readonly (string | { text: string; href: string })[];

export interface GuideField<F extends string> {
  id: F;
  label: string;
  placeholder?: string;
  /** A key: typed hidden, read only when the test starts, and sent through a secure field. */
  secret?: true;
  /** What becomes of a key, when it isn't kept in the vault. */
  hint?: string;
  /** What it must look like, as a field's `pattern`, and that in words. */
  pattern?: { source: string; words: string };
}

export interface GuideStep<F extends string> {
  /** What to do, a verb first. One action. */
  title: string;
  line?: Sentence;
  /** Values to take there as they are. */
  copy?: readonly { label?: string; value: string }[];
  /** What to do once these are there, before the fields. */
  then?: Sentence;
  fields?: readonly GuideField<F>[];
}

/** What a check found, in words: never the provider's. */
export interface Finding {
  text: string;
  note?: string | Sentence;
}

export interface Problem extends Finding {
  note: string | Sentence;
  step: number;
  again?: true;
}

export interface GuideTest<C extends string, P extends string> {
  button: string;
  /** Each check of the test, in order, once it passed. */
  checks: Readonly<Record<C, Finding>>;
  /**
   * Each problem the test can find, and the step that fixes it, from 1. Its note names that step or opens its page;
   * with `again`, a button beside it takes that step again.
   */
  problems: Readonly<Record<P, Problem>>;
}

export interface Guide<
  F extends string = string,
  C extends string = string,
  P extends string = string,
> {
  /** Stable: never rename it. */
  id: string;
  name: string;
  steps: readonly GuideStep<F>[];
  /** Its test, or why there is none. */
  test: GuideTest<C, P> | { none: string };
}

/** What the test found: for each check, its problem, or null once passed. */
export type Results<C extends string, P extends string> = Readonly<Record<C, P | null>>;
