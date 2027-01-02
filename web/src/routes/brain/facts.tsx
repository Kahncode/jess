// The facts of a page, each with how Jess knows it. What was worked out or claimed can be confirmed or deleted.

import { Button } from "@/components/button";
import { MarkdownLine } from "@/components/markdown";
import { Line, Lines, Warning } from "@/components/surfaces";
import { plainLine } from "@/lib/markdown";
import { useFormat } from "@/shell/format";
import type { Page } from "./data";
import { useDeciding } from "./use-deciding";
import { howKnown } from "./words";

export function Facts({ page }: { page: Page }) {
  const format = useFormat();
  const { busy, refused, send, writes } = useDeciding();
  if (!page.facts.length) return null;
  return (
    <section className="sec" aria-label="Facts">
      <h2>Facts</h2>
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        {page.facts.map((fact, i) => {
          const about = plainLine(fact.text);
          return (
            <Line
              key={`${String(i)} ${fact.text}`}
              wrap
              main={
                <span className={`sure ${fact.confidence}`}>
                  <MarkdownLine text={fact.text} />
                </span>
              }
              note={howKnown(format, fact)}
              end={
                fact.confidence !== "stated" && (
                  <>
                    <Button
                      action="confirm"
                      small
                      disabled={busy}
                      aria-label={`Confirm: ${about}`}
                      onClick={() => {
                        void send(writes.confirm(page.path, fact.text));
                      }}
                    >
                      Confirm
                    </Button>
                    <Button
                      action="delete"
                      small
                      disabled={busy}
                      aria-label={`Delete: ${about}`}
                      onClick={() => {
                        void send(writes.forget(page.path, fact.text));
                      }}
                    >
                      Delete
                    </Button>
                  </>
                )
              }
            />
          );
        })}
      </Lines>
    </section>
  );
}
