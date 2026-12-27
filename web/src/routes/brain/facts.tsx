// The facts of a page, each with how Jess knows it. What was worked out or claimed can be confirmed or deleted.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { Inline } from "@/routes/projects/markdown";
import { useFormat } from "@/shell/format";
import type { Fact, Page } from "./data";
import { howKnown, lineWords } from "./words";
import { useBrainWrites } from "./writes";

const REFUSED: Record<string, string> = {
  fact_not_found: "This fact changed since. Here it is as it is now.",
  updating: "I'm updating, so nothing can change until I'm back.",
};

function useDeciding(path: string) {
  const writes = useBrainWrites();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const send = async (write: Promise<Page>) => {
    setBusy(true);
    setRefused("");
    try {
      await write;
    } catch (error) {
      const code = error instanceof ApiError ? error.code : null;
      setRefused(REFUSED[code ?? ""] ?? "I couldn't change this. Try again.");
      void queryClient.invalidateQueries({ queryKey: ["brain"] });
    } finally {
      setBusy(false);
    }
  };
  return {
    busy,
    refused,
    confirm: (fact: Fact) => void send(writes.confirm(path, fact.text)),
    forget: (fact: Fact) => void send(writes.forget(path, fact.text)),
  };
}

export function Facts({ page }: { page: Page }) {
  const format = useFormat();
  const { busy, refused, confirm, forget } = useDeciding(page.path);
  if (!page.facts.length) return null;
  return (
    <section className="sec" aria-label="Facts">
      <h2>Facts</h2>
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        {page.facts.map((fact, i) => {
          const about = lineWords(fact.text);
          return (
            <Line
              key={`${String(i)} ${fact.text}`}
              wrap
              main={
                <span className={`sure ${fact.confidence}`}>
                  <Inline text={fact.text} />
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
                        confirm(fact);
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
                        forget(fact);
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
