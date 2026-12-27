// "Change it" (features §9): what should change, said in your words, in a form under the card.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";

export interface ChangeFormProps {
  /** What happens once it is said. */
  hint: string;
  busy?: boolean | undefined;
  onSay: (change: string) => void;
  onClose: () => void;
}

export function ChangeForm({ hint, busy, onSay, onClose }: ChangeFormProps) {
  const [change, setChange] = useState("");
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (change.trim() && !busy) onSay(change.trim());
  };
  return (
    <form className="grid gap-3" onSubmit={submit}>
      <Field
        label="What should change?"
        hint={hint}
        value={change}
        maxLength={2000}
        autoFocus
        required
        onChange={(event) => {
          setChange(event.target.value);
        }}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" action="edit" disabled={busy}>
          Change it this way
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it as it is
        </Button>
      </div>
    </form>
  );
}
