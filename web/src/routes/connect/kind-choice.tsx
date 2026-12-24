// Whose account it is, which says what app it needs (D69).

import type { GoogleKind } from "@/guides/google";
import { colorIn, uncolor } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

const KINDS: readonly { id: GoogleKind; name: string; note: string }[] = [
  {
    id: "personal",
    name: "A personal account",
    note: "It ends in gmail.com, or nobody manages it for you",
  },
  { id: "work", name: "A work or school account", note: "An organization manages it" },
];

function Kind({
  name,
  note,
  chosen,
  onChoose,
}: {
  name: string;
  note: string;
  chosen: boolean;
  onChoose: () => void;
}) {
  const { ref } = useDrawn<HTMLButtonElement, boolean>(chosen, (marks, option, was) => {
    if (chosen) colorIn(marks, option);
    else if (was) uncolor(marks, option);
  });
  return (
    <button ref={ref} type="button" className="opt" aria-pressed={chosen} onClick={onChoose}>
      <i />
      <span>
        {name}
        <br />
        <span className="small muted">{note}</span>
      </span>
    </button>
  );
}

export function KindChoice({
  kind,
  onChange,
}: {
  kind: GoogleKind;
  onChange: (kind: GoogleKind) => void;
}) {
  return (
    <div className="opts" role="group" aria-label="Kind of account">
      {KINDS.map(({ id, name, note }) => (
        <Kind
          key={id}
          name={name}
          note={note}
          chosen={id === kind}
          onChoose={() => {
            onChange(id);
          }}
        />
      ))}
    </div>
  );
}
