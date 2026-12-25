// What every pane beside the week has: its title with when it is, and its facts.

import type { ReactNode } from "react";

import { useFormat } from "@/shell/format";
import type { Entry } from "./arrange";
import { nameOf, whenOf } from "./words";

export const DETAILS_ID = "week-details";

export function Head({ entry }: { entry: Entry }) {
  const format = useFormat();
  return (
    <div>
      <h2 className="p-panetitle" id={DETAILS_ID} tabIndex={-1}>
        {nameOf(entry)}
      </h2>
      <p className="muted num">{whenOf(entry, format)}</p>
    </div>
  );
}

/** Those that are known. */
export function Facts({ facts }: { facts: [term: string, value: ReactNode][] }) {
  return (
    <dl className="p-facts">
      {facts.map(
        ([term, value]) =>
          value && (
            <div key={term}>
              <dt>{term}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}
