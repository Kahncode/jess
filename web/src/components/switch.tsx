/** On or off, for a setting that applies at once, such as showing keys on buttons. */
export function Switch({
  label,
  on,
  onChange,
}: {
  /** What it turns on, for assistive technology: the line beside it says it too. */
  label: string;
  on: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <button
      type="button"
      className="switch"
      role="switch"
      aria-checked={on}
      aria-label={label}
      onClick={() => {
        onChange(!on);
      }}
    />
  );
}
