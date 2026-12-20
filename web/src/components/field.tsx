import { type ComponentProps, type ReactNode, useId } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";

export interface FieldProps extends Omit<ComponentProps<"input">, "className"> {
  /** Its label: shown above it, or only to assistive technology when `hideLabel`. */
  label: string;
  hideLabel?: boolean | undefined;
  /** An icon or a control at its end, such as the microphone. */
  end?: ReactNode | undefined;
  /** A line under it: the last value, a hint. */
  hint?: string | undefined;
}

/** A text field. Never under 16 px: iOS would zoom in. */
export function Field({ label, hideLabel, end, hint, ...input }: FieldProps) {
  const id = useId();
  const field = (
    <span className="field">
      <input id={id} aria-label={hideLabel ? label : undefined} {...input} />
      {end}
    </span>
  );
  if (hideLabel && !hint) return field;
  return (
    <div className="grid gap-1">
      {!hideLabel && (
        <label className="label" htmlFor={id}>
          {label}
        </label>
      )}
      {field}
      {hint && <span className="small muted">{hint}</span>}
    </div>
  );
}

/** Ask or add anything: the field Jess listens on, with the microphone. */
export function JessBar(props: Omit<FieldProps, "label" | "hideLabel" | "end">) {
  return (
    <Field
      label="Ask or add anything"
      hideLabel
      placeholder="Ask or add anything"
      end={<Icon name="mic" />}
      {...props}
    />
  );
}

export interface SecretFieldProps {
  label: string;
  /** When it was saved, already formatted. The value itself never comes back. */
  saved: string;
  hint?: string | undefined;
  onReplace: () => void;
}

/** A secret: when it was saved, and Replace. */
export function SecretField({ label, saved, hint, onReplace }: SecretFieldProps) {
  const id = useId();
  return (
    <div className="secret grid gap-1">
      <span className="label" id={id}>
        {label}
      </span>
      <span className="field secret" role="group" aria-labelledby={id}>
        <Icon name="lock" />
        <span className="min-w-0 flex-1">Saved {saved}</span>
        <Button action="connect" small onClick={onReplace} aria-label={`Replace ${label}`}>
          Replace
        </Button>
      </span>
      {hint && <span className="small muted">{hint}</span>}
    </div>
  );
}
