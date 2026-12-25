// A limit a month, typed in dollars: saved on Enter or on leaving the field, as at a line's end, or with its Save
// button. Emptied, the limit goes; the one for everything can't be.

import { type SubmitEvent, useId, useState } from "react";

import { Button } from "@/components/button";
import { refusalText } from "@/routes/settings/data";
import { type Target, typedAmount, useSetLimit } from "./data";

const NOT_AN_AMOUNT = "Type an amount in dollars, up to 100,000.";

/** What is typed, until it is saved: then what Jess holds shows again. */
function useLimit(target: Target, amount: number | null) {
  const setLimit = useSetLimit();
  const held = amount === null ? "" : String(amount);
  const [typed, setTyped] = useState<string | null>(null);
  const [refused, setRefused] = useState("");
  const everything = !target.space_id && !target.project_id && !target.routine;
  /** Whether it holds now what was typed. */
  const save = async (): Promise<boolean> => {
    const text = (typed ?? held).trim();
    if (text === held) {
      setTyped(null);
      setRefused("");
      return true;
    }
    const next = typedAmount(text);
    if (next === null && (text !== "" || everything)) {
      setRefused(NOT_AN_AMOUNT);
      return false;
    }
    try {
      await setLimit(target, next);
      setTyped(null);
      setRefused("");
      return true;
    } catch (error) {
      setRefused(refusalText(error, {}));
      return false;
    }
  };
  return { value: typed ?? held, setTyped, refused, save };
}

export interface LimitFieldProps {
  target: Target;
  /** What it is on, for assistive technology: "Work". */
  name: string;
  /** null: none. */
  amount: number | null;
  /** Its label, shown above it, with a Save button beside it. */
  label?: string;
  /** Once saved with the button. */
  onSaved?: () => void;
}

export function LimitField({ target, name, amount, label, onSaved }: LimitFieldProps) {
  const id = useId();
  const { value, setTyped, refused, save } = useLimit(target, amount);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    void save().then((saved) => {
      if (saved) onSaved?.();
    });
  };
  const field = (
    <span className="field short">
      <input
        id={id}
        className="num"
        inputMode="decimal"
        autoComplete="off"
        aria-label={label ? undefined : `Most a month for ${name}, in dollars`}
        aria-invalid={refused ? true : undefined}
        placeholder="No limit"
        value={value}
        onChange={(event) => {
          setTyped(event.target.value);
        }}
        onBlur={label ? undefined : () => void save()}
      />
    </span>
  );
  return (
    <form className="grid gap-1" onSubmit={submit} noValidate>
      {label ? (
        <>
          <label className="label" htmlFor={id}>
            {label}
          </label>
          <span className="flex items-center gap-2">
            {field}
            <Button type="submit" action="confirm">
              Save
            </Button>
          </span>
        </>
      ) : (
        field
      )}
      {refused && (
        <span className="small" role="alert">
          {refused}
        </span>
      )}
    </form>
  );
}
