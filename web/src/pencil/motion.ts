// How long things take, and the marks a component has drawn. Every duration and easing is a token of
// web/design/tokens.json, read when it is used, so a mode or a user's theme that changes one changes the motion
// (docs/design/DESIGN.md, Themes).

/** A duration token. */
export type Duration =
  | "pencil-tick"
  | "pencil-line"
  | "pencil-rub"
  | "pencil-write"
  | "pencil-bounce"
  | "pencil-dust"
  | "pencil-pause"
  | "pencil-stagger"
  | "pencil-loop"
  | "pencil-under"
  | "pencil-ray"
  | "pencil-tally"
  | "pencil-answer"
  | "pencil-hold"
  | "pencil-letter"
  | "pencil-scribble"
  | "pencil-arrow"
  | "pencil-doodle"
  | "pencil-voice"
  | "answer-mark"
  | "answer-move"
  | "motion-room"
  | "motion-fold";

/** An easing token. */
export type Easing = "ease-pencil" | "ease-spring" | "ease-leave" | "ease-arrive" | "ease-fold";

/** A vibration token: one length, or a pattern of them. */
export type Haptic = "haptic-tap" | "haptic-finish";

function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}

/** Milliseconds from a CSS time: `230ms`, `0.23s`. Anything else is 0. */
export function toMs(value: string): number {
  const match = /^(-?[\d.]+)(m?s)$/.exec(value.trim());
  if (!match) return 0;
  const amount = Number(match[1]);
  return match[2] === "s" ? amount * 1000 : amount;
}

/**
 * Whether marks appear finished: when the device asks for reduced motion, or when the page sets
 * `data-motion="reduced"` on the root (the gallery's switch). The CSS has the same rule.
 */
export function prefersStill(): boolean {
  if (document.documentElement.dataset.motion === "reduced") return true;
  return typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
}

/** A short tap on a phone that can vibrate. */
export function vibrate(name: Haptic): void {
  const pattern = token(name).split(/\s+/).map(toMs).filter(Boolean);
  if (pattern.length && typeof navigator.vibrate === "function") navigator.vibrate(pattern);
}

/**
 * The marks of one component, and every timer and animation drawing them. `clear()` stops and removes all of it: a
 * component calls it when it unmounts, so nothing is left drawing on a detached element.
 */
export class Marks {
  private readonly undo = new Set<() => void>();
  private instant = false;
  /** How many times the marks were cleared: a component that remounts draws its state again. */
  clears = 0;

  /** Whether durations are 0 now: reduced motion, or drawing what was already there. */
  get still(): boolean {
    return this.instant || prefersStill();
  }

  /** A duration token in milliseconds: 0 when still or when the token is missing. */
  ms(name: Duration): number {
    return this.still ? 0 : toMs(token(name));
  }

  /** An easing token; empty when it is missing, and an animation given none keeps the browser's default. */
  easing(name: Easing): string {
    return token(name);
  }

  /** A short tap on a phone that can vibrate, for a mark made now: not for one already there. */
  vibrate(name: Haptic): void {
    if (!this.instant) vibrate(name);
  }

  /** Draws `draw` with every duration 0: marks already there when a component first shows. */
  finished(draw: () => void): void {
    this.instant = true;
    try {
      draw();
    } finally {
      this.instant = false;
    }
  }

  /** Runs `then` after `delay` milliseconds, unless cleared first. */
  later(then: () => void, delay: number): void {
    if (delay <= 0) {
      then();
      return;
    }
    const cancel = () => {
      clearTimeout(id);
    };
    const id = setTimeout(() => {
      this.undo.delete(cancel);
      then();
    }, delay);
    this.undo.add(cancel);
  }

  /** Resolves after `delay` milliseconds; never, if cleared first, so a sequence stops where it is. */
  wait(delay: number): Promise<void> {
    return new Promise((resolve) => {
      this.later(resolve, delay);
    });
  }

  /** Animates `element` and keeps the animation, to cancel it on clear. Resolves when it ends. */
  animate(element: Element, frames: Keyframe[], options: KeyframeAnimationOptions): Promise<void> {
    if (typeof element.animate !== "function") return Promise.resolve();
    const { easing, ...rest } = options;
    const animation = element.animate(frames, easing ? { ...rest, easing } : rest);
    const cancel = () => {
      animation.cancel();
    };
    this.undo.add(cancel);
    return animation.finished.then(
      () => {
        this.undo.delete(cancel);
      },
      () => new Promise<void>(() => undefined),
    );
  }

  /** Keeps a drawn element, to remove it on clear. */
  keep<T extends Element>(element: T): T {
    this.undo.add(() => {
      element.remove();
    });
    return element;
  }

  clear(): void {
    for (const undo of this.undo) undo();
    this.undo.clear();
    this.clears += 1;
  }
}
