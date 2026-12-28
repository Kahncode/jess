// The line "Next:" under anything with something under it (plan-projects.js): what comes next and when, or why nothing
// does. Code picks it, in the API.

import { useFormat } from "@/shell/format";
import type { Item } from "./data";
import { nextWords } from "./words";

export function NextStepLine({ item }: { item: Pick<Item, "next_step"> }) {
  const format = useFormat();
  if (!item.next_step) return null;
  const { text, when } = nextWords(format, item.next_step);
  return (
    <span className="small p-nextstep">
      <span className="muted">Next:</span> {text}
      {when && (
        <>
          , <span className="num">{when}</span>
        </>
      )}
    </span>
  );
}
