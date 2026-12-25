// Changing a rule, under its row, or adding one: its fields, then Save and Leave it.

import { type ReactNode, type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import type { Kind, Parameters } from "./data";
import { draftOf, parametersOf } from "./draft";
import { RuleFields } from "./fields";

export function RuleForm({
  title,
  kind,
  parameters,
  before,
  adding,
  onSave,
  onRemove,
  onClose,
}: {
  title: string;
  kind: Kind;
  parameters?: Parameters | undefined;
  /** What it applies to, for a new one. */
  before?: ReactNode;
  adding?: boolean;
  onSave: (parameters: Parameters) => void;
  onRemove?: (() => void) | undefined;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(() => draftOf(parameters));
  const [wrong, setWrong] = useState(false);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const next = parametersOf(kind, draft);
    setWrong(!next);
    if (next) onSave(next);
  };
  return (
    // Its own words say what is wrong, on every device
    <form className="card" aria-label={title} onSubmit={submit} noValidate>
      <h3>{title}</h3>
      {before}
      <RuleFields
        kind={kind}
        draft={draft}
        set={(changes) => {
          setDraft((now) => ({ ...now, ...changes }));
        }}
      />
      {wrong && <Warning>Something is missing, or too long. Check it and save again.</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action={adding ? "add" : "confirm"}>
          {adding ? "Add it" : "Save"}
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
        {onRemove && (
          <Button action="delete" variant="delete" onClick={onRemove}>
            Remove
          </Button>
        )}
      </div>
    </form>
  );
}
