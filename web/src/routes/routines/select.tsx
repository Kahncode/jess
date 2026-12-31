// A choice among a few or many, with its label above it.

import { type ReactNode, useId } from "react";

export function Select({
  label,
  value,
  onPick,
  required,
  children,
}: {
  label: string;
  value: string;
  onPick: (value: string) => void;
  required?: boolean | undefined;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <div className="min-w-0 grid flex-1 basis-[200px] gap-1">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <select
        id={id}
        className="field"
        required={required}
        value={value}
        onChange={(event) => {
          onPick(event.target.value);
        }}
      >
        {children}
      </select>
    </div>
  );
}
