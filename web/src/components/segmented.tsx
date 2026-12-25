export interface Segment {
  id: string;
  label: string;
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
          onClick={() => {
            onChange(segment.id);
          }}
        >
          {segment.label}
        </button>
      ))}
    </span>
  );
}
