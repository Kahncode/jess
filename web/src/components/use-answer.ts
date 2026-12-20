import { useRef, useState } from "react";

import { leave, tickAndFold } from "@/pencil/moments";
import { useMarks } from "@/pencil/use-marks";

/**
 * The beat of every answer, an option or a button alike (docs/design/DESIGN.md, Motion): `onAnswer` runs on the press,
 * then what was pressed is marked while the others step back, then the card steps out and `onDone` lets the next
 * question take its place. With `fold`, the card is ticked and folds away instead, as in a list of cards. Presses during
 * the beat are ignored, so none lands on a question not yet seen; other cards are not blocked.
 */
export function useAnswer<T>(
  onAnswer: (answer: T) => void,
  onDone?: (answer: T) => void,
  fold = false,
) {
  const marks = useMarks();
  const card = useRef<HTMLElement>(null);
  const busy = useRef(false);
  const [answer, setAnswer] = useState<T | null>(null);
  const [beat, setBeat] = useState(false);

  async function play(value: T) {
    await marks.wait(marks.ms("answer-mark"));
    if (card.current) await (fold ? tickAndFold(marks, card.current) : leave(marks, card.current));
    busy.current = false;
    setBeat(false);
    onDone?.(value);
  }

  function press(value: T) {
    if (busy.current) return;
    busy.current = true;
    setAnswer(value);
    setBeat(true);
    onAnswer(value);
    void play(value);
  }

  return { card, answer, beat, press };
}
