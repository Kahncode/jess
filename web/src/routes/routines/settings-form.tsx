// What a part Jess has, or a script, is given, to fill in before it is added, or to change.

import { type SubmitEvent, useId } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Line, Lines, Warning } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { LeaveIt } from "@/shell/ask-before-leaving";
import { Select } from "./select";
import type { Setting, TypedSettings } from "./typed-settings";
import { useSending } from "./use-sending";

interface OneProps {
  setting: Setting;
  value: string | boolean;
  first: boolean;
  onType: (value: string | boolean) => void;
}

function ListField({ setting: { label, hint, required }, value, first, onType }: OneProps) {
  const id = useId();
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        {label}, one on each line
      </label>
      <textarea
        id={id}
        className="write"
        rows={3}
        required={required}
        autoFocus={first}
        value={String(value)}
        onChange={(event) => {
          onType(event.target.value);
        }}
      />
      {hint && <span className="small muted">{hint}</span>}
    </div>
  );
}

function One(props: OneProps) {
  const { setting, value, first, onType } = props;
  const { label, hint, kind, required, options, least, most } = setting;
  if (kind === "boolean")
    return (
      <Lines>
        <Line
          main={label}
          note={hint}
          end={<Switch label={label} on={value === true} onChange={onType} />}
        />
      </Lines>
    );
  if (kind === "list") return <ListField {...props} />;
  if (kind === "choice")
    return (
      <Select label={label} value={String(value)} required={required} onPick={onType}>
        <option value="">{required ? "Pick one" : "Not set"}</option>
        {options.map((each) => (
          <option key={each}>{each}</option>
        ))}
      </Select>
    );
  const numeric = kind !== "text";
  return (
    <Field
      label={label}
      hint={hint}
      type={numeric ? "number" : "text"}
      min={least}
      max={most}
      step={kind === "number" ? "any" : undefined}
      required={required}
      autoFocus={first}
      autoComplete="off"
      value={String(value)}
      onChange={(event) => {
        onType(event.target.value);
      }}
    />
  );
}

export interface SettingsFormProps {
  /** What the part is, as its row says. */
  name: string;
  fields: readonly Setting[];
  typed: TypedSettings;
  onType: (typed: TypedSettings) => void;
  unsaved: boolean;
  /** Throws the API's refusal. */
  onSave: () => Promise<void> | void;
  onLeave: () => void;
}

export function SettingsForm(props: SettingsFormProps) {
  const { name, fields, typed, onType, unsaved, onSave, onLeave } = props;
  const { refused, busy, send } = useSending();
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    void send(onSave);
  };
  return (
    <form className="card" aria-label={name} onSubmit={submit}>
      <h3>{name}</h3>
      {fields.map((setting, i) => (
        <One
          key={setting.name}
          setting={setting}
          value={typed[setting.name] ?? ""}
          first={i === 0}
          onType={(value) => {
            onType({ ...typed, [setting.name]: value });
          }}
        />
      ))}
      {refused && <Warning>{refused}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm" variant="primary" aria-disabled={busy || undefined}>
          Save
        </Button>
        <LeaveIt unsaved={unsaved} onLeave={onLeave} />
      </div>
    </form>
  );
}
