// Renaming in place: the line becomes a field with its name, Save and Leave it. Escape leaves it too.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";

export function RenameForm({
  label,
  name,
  maxLength,
  onSave,
  onClose,
}: {
  /** The field's label: "New name for Work". */
  label: string;
  name: string;
  maxLength: number;
  onSave: (name: string) => void;
  onClose: () => void;
}) {
  const [value, setValue] = useState(name);
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = value.trim();
    if (!trimmed || trimmed === name) onClose();
    else onSave(trimmed);
  };
  return (
    <form
      className="add"
      onSubmit={submit}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <Field
        label={label}
        hideLabel
        value={value}
        maxLength={maxLength}
        autoFocus
        onChange={(event) => {
          setValue(event.target.value);
        }}
      />
      <Button action="confirm" type="submit">
        Save
      </Button>
      <Button action="close" onClick={onClose}>
        Leave it
      </Button>
    </form>
  );
}
