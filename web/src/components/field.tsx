import {
  type ComponentProps,
  type ReactNode,
  type Ref,
  type SubmitEvent,
  useId,
  useRef,
  useState,
} from "react";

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

/** The send button of a field Jess reads, or Stop while it replies: a square in the field's end. */
export function SendButton({ onStop }: { onStop?: (() => void) | undefined }) {
  return onStop ? (
    <button type="button" className="send" aria-label="Stop" title="Stop" onClick={onStop}>
      <i />
    </button>
  ) : (
    <button type="submit" className="send" aria-label="Send" title="Send">
      <Icon name="plane" />
    </button>
  );
}

/** The field Jess reads, with Send, or with Stop when `onStop` is given. In a form, which sends it. */
export function JessBar({
  label,
  onStop,
  mic,
  ...input
}: Omit<FieldProps, "hideLabel" | "end" | "hint"> & {
  onStop?: (() => void) | undefined;
  /** Before the button: the microphone. */
  mic?: ReactNode | undefined;
}) {
  return (
    <Field
      label={label}
      hideLabel
      placeholder={label}
      maxLength={20_000}
      autoComplete="off"
      enterKeyHint="send"
      end={
        <>
          {mic}
          <SendButton onStop={onStop} />
        </>
      }
      {...input}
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

/**
 * A code of another service to type in a form of its own, `secret` when it is never shown. It is read from its field when
 * the form is sent, and in no state; the browser neither corrects it nor offers to keep it.
 */
export function CodeInput({
  label,
  ref,
  secret,
  hint,
}: {
  label: string;
  ref: Ref<HTMLInputElement>;
  secret?: boolean;
  hint?: string | undefined;
}) {
  const id = useId();
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <span className={secret ? "field secret" : "field"}>
        {secret && <Icon name="lock" />}
        <input
          id={id}
          ref={ref}
          type={secret ? "password" : "text"}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
        />
      </span>
      {hint && <span className="small muted">{hint}</span>}
    </div>
  );
}

export interface SecretInputProps {
  label: string;
  hint: string;
  /** Saves the value; the field is emptied at once, and takes no other until it ends. */
  onSave: (value: string) => Promise<void>;
  onClose: () => void;
}

/** Reads the field when it is submitted, empties it, and saves what it held. */
function useSaveOnce(onSave: SecretInputProps["onSave"]) {
  const input = useRef<HTMLInputElement>(null);
  const [saving, setSaving] = useState(false);
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    // Pasted keys often bring a space or a line's end with them
    const value = input.current?.value.trim();
    if (!input.current || !value || saving) return;
    input.current.value = "";
    setSaving(true);
    void onSave(value).finally(() => {
      setSaving(false);
    });
  };
  return { input, saving, submit };
}

/**
 * A secret's value being typed. It is read from the field when saved, and in no state, so nothing else ever holds it;
 * the browser neither shows it, corrects it nor offers to keep it.
 */
export function SecretInput({ label, hint, onSave, onClose }: SecretInputProps) {
  const id = useId();
  const { input, saving, submit } = useSaveOnce(onSave);
  return (
    <form
      className="grid gap-2"
      onSubmit={submit}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <div className="grid gap-1">
        <label className="label" htmlFor={id}>
          {label}
        </label>
        <span className="field secret">
          <Icon name="lock" />
          <input
            id={id}
            ref={input}
            type="password"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
          />
        </span>
        <span className="small muted">{hint}</span>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" variant="primary" type="submit" disabled={saving}>
          Save
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
