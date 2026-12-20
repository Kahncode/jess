import { useEffectEvent, useLayoutEffect, useRef, useState } from "react";

import { Marks } from "@/pencil/motion";

/** The marks of a component: everything it drew is stopped and removed when it unmounts. */
export function useMarks(): Marks {
  const [marks] = useState(() => new Marks());
  useLayoutEffect(
    () => () => {
      marks.clear();
    },
    [marks],
  );
  return marks;
}

/**
 * Draws on the element of the returned ref when `state` changes, after the state is already shown: `draw` gets the
 * state it was in. The first time, and again after the marks were cleared, `draw` gets `undefined` and runs with every
 * duration 0, so what was already done shows finished.
 */
export function useDrawn<E extends Element, T>(
  state: T,
  draw: (marks: Marks, element: E, was: T | undefined) => void,
) {
  const ref = useRef<E>(null);
  const marks = useMarks();
  const last = useRef<{ state: T; clears: number } | null>(null);
  const onChange = useEffectEvent((element: E, was: { state: T } | null) => {
    if (!was)
      marks.finished(() => {
        draw(marks, element, undefined);
      });
    else if (was.state !== state) draw(marks, element, was.state);
  });
  useLayoutEffect(() => {
    const element = ref.current;
    if (!element) return;
    const was = last.current?.clears === marks.clears ? last.current : null;
    last.current = { state, clears: marks.clears };
    onChange(element, was);
  }, [state, marks]);
  return { ref, marks };
}
