export interface Segment {
  id: string;
  label: string;
  /** Beside its label, quieter: "3 of 12". */
  note?: string | undefined;
  /** It can't be chosen. */
  disabled?: boolean | undefined;
}

/** A switcher between a few views, such as spaces: one is pressed, or none with null. */
export function Segmented({
  label,
  segments,
  value,
  onChange,
}: {
  label: string;
  segments: Segment[];
  value: string | null;
  onChange: (id: string) => void;
}) {
  return (
    <span className="seg" role="group" aria-label={label}>
      {segments.map((segment) => (
        <button
          key={segment.id}
          type="button"
          aria-pressed={segment.id === value}
          disabled={segment.disabled}
          onClick={() => {
            onChange(segment.id);
          }}
        >
          {segment.label}
          {segment.note && (
            <>
              {" "}
              <span className="muted num">{segment.note}</span>
            </>
          )}
        </button>
      ))}
    </span>
  );
}
