// Whose account it is, which says what app it needs (D69).

import type { GoogleKind } from "@/guides/google";
import { Option } from "@/routes/connect/option";

const KINDS: readonly { id: GoogleKind; name: string; note: string }[] = [
  {
    id: "personal",
    name: "A personal account",
    note: "It ends in gmail.com, or nobody manages it for you",
  },
  { id: "work", name: "A work or school account", note: "An organization manages it" },
];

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
        <Option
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
