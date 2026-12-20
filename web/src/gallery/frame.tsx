import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";

/** One component in the gallery, under its name. */
export function Part({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="part grid content-start gap-2">
      <span className="label">{name}</span>
      {children}
    </div>
  );
}

/** A gallery section. */
export function Section({
  title,
  lede,
  children,
}: {
  title: string;
  lede?: string;
  children: ReactNode;
}) {
  return (
    <section className="grid gap-4">
      <h2>{title}</h2>
      {lede && <p className="max-w-[70ch] text-ink-muted">{lede}</p>}
      {children}
    </section>
  );
}

/** A card that can be answered once: after the answer, what was said and a way to ask again. */
export function Answerable({
  render,
}: {
  render: (onDone: (answer: string) => void) => ReactNode;
}) {
  const [round, setRound] = useState(0);
  const [said, setSaid] = useState<string | null>(null);
  if (said !== null) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <span className="small muted">Answered: {said}</span>
        <Button
          action="repeat"
          small
          onClick={() => {
            setSaid(null);
            setRound(round + 1);
          }}
        >
          Ask again
        </Button>
      </div>
    );
  }
  return <div key={round}>{render(setSaid)}</div>;
}
