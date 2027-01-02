// Two versions of one text, a task's notes or a page of the Brain (plan-item-1-more.js): what each has alone is marked.
// Nothing is merged: you keep one, or edit both together.

import { Button } from "@/components/button";
import { Markdown } from "@/components/markdown";

interface VersionProps {
  title: string;
  note: string;
  text: string;
  /** The other version: what this one doesn't share with it is marked. */
  other: string;
  keep: string;
  onKeep: () => void;
}

function Version({ title, note, text, other, keep, onKeep }: VersionProps) {
  return (
    <div className="card" role="group" aria-label={title}>
      <div>
        <h3>{title}</h3>
        <p className="small muted">{note}</p>
      </div>
      <Markdown page text={text} other={other} />
      <div>
        <Button action="confirm" onClick={onKeep}>
          {keep}
        </Button>
      </div>
    </div>
  );
}

export interface VersionsProps {
  /** The heading over them, when the page doesn't name them already. */
  title?: string;
  question: string;
  mine: string;
  saved: string;
  onKeepMine: () => void;
  onKeepSaved: () => void;
  onBoth: () => void;
}

export function Versions(props: VersionsProps) {
  const { title, question, mine, saved, onKeepMine, onKeepSaved, onBoth } = props;
  return (
    <section className="p-section" aria-label={title ?? "Both versions"}>
      {title && <h2>{title}</h2>}
      <p>{question}</p>
      <div className="p-versions">
        <Version
          title="Yours"
          note="Not saved"
          text={mine}
          other={saved}
          keep="Keep yours"
          onKeep={onKeepMine}
        />
        <Version
          title="Saved since"
          note="Saved while you were writing"
          text={saved}
          other={mine}
          keep="Keep this one"
          onKeep={onKeepSaved}
        />
      </div>
      <div>
        <Button action="edit" onClick={onBoth}>
          Edit both together
        </Button>
      </div>
    </section>
  );
}
