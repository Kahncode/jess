// What is known of a person: their addresses, and the facts of their page. What someone else claimed or Jess worked out
// is marked, and yours to confirm or delete.

import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import type { Sureness } from "@/components/fact";
import { refusalText } from "@/routes/settings/data";
import { CHANNELS } from "@/routes/writing/data";
import { useFormat } from "@/shell/format";
import { type Fact, howKnown, type Person, type PersonWrites, saysSo } from "./data";

const REFUSED = {
  fact_not_found: "This changed since. Here it is as it is now.",
  not_found: "This changed since. Here it is as it is now.",
};

function useDeciding() {
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const run = async (write: () => Promise<void>) => {
    setBusy(true);
    setRefused("");
    try {
      await write();
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
    setBusy(false);
  };
  return { busy, refused, run };
}

function Known({
  text,
  sureness,
  note,
  busy,
  onConfirm,
  onDelete,
}: {
  text: string;
  sureness: Sureness;
  note: ReactNode;
  busy: boolean;
  onConfirm: () => void;
  onDelete: () => void;
}) {
  return (
    <Line
      wrap
      main={<span className={`sure ${sureness}`}>{text}</span>}
      note={note}
      end={
        sureness !== "stated" && (
          <>
            <Button
              action="confirm"
              small
              disabled={busy}
              aria-label={`Confirm: ${text}`}
              onClick={onConfirm}
            >
              Confirm
            </Button>
            <Button
              action="delete"
              small
              disabled={busy}
              aria-label={`Delete: ${text}`}
              onClick={onDelete}
            >
              Delete
            </Button>
          </>
        )
      }
    />
  );
}

export function Addresses({
  addresses,
  writes,
}: {
  addresses: Person["addresses"];
  writes: PersonWrites;
}) {
  const { busy, refused, run } = useDeciding();
  if (!addresses.length) return <p className="muted">I know of none yet.</p>;
  return (
    <>
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        {addresses.map(({ id, address, channel, claimed_by }) => (
          <Known
            key={id}
            text={address}
            sureness={claimed_by === null ? "stated" : "claimed"}
            note={claimed_by === null ? CHANNELS[channel] : saysSo(claimed_by)}
            busy={busy}
            onConfirm={() => void run(() => writes.confirmAddress(id))}
            onDelete={() => void run(() => writes.deleteAddress(id))}
          />
        ))}
      </Lines>
    </>
  );
}

export function Facts({
  path,
  facts,
  writes,
}: {
  path: string;
  facts: readonly Fact[];
  writes: PersonWrites;
}) {
  const format = useFormat();
  const { busy, refused, run } = useDeciding();
  return (
    <>
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        {facts.map((fact) => (
          <Known
            key={fact.text}
            text={fact.text}
            sureness={fact.confidence}
            note={howKnown(format, fact)}
            busy={busy}
            onConfirm={() => void run(() => writes.confirmFact(path, fact.text))}
            onDelete={() => void run(() => writes.deleteFact(path, fact.text))}
          />
        ))}
      </Lines>
    </>
  );
}
