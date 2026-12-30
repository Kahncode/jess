// Keep in touch (features §16c): the rhythm you choose for a person. When it has been that long, their follow-up comes
// up.

import { Link } from "@tanstack/react-router";
import { useRef, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Line, Lines, Warning } from "@/components/surfaces";
import { useFocusInside } from "@/shell/focus";
import { useFormat } from "@/shell/format";
import { everyWords, type Person } from "./data";
import { usePeopleWrites, useSending } from "./writes";

const WEEK = 7;
const USUAL = 6 * WEEK;
const MOST_WEEKS = 104;

function Another({ onSave, onClose }: { onSave: (days: number) => void; onClose: () => void }) {
  const form = useFocusInside();
  const [weeks, setWeeks] = useState("");
  const count = Number(weeks);
  const fits = Number.isInteger(count) && count >= 1 && count <= MOST_WEEKS;
  return (
    <form
      ref={form}
      className="flex flex-wrap items-end gap-2"
      aria-label="Another rhythm"
      onSubmit={(event) => {
        event.preventDefault();
        if (fits) onSave(count * WEEK);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <Field
        label="Weeks between"
        type="number"
        inputMode="numeric"
        min={1}
        max={MOST_WEEKS}
        required
        value={weeks}
        onChange={(event) => {
          setWeeks(event.target.value);
        }}
      />
      <Button type="submit" action="confirm" disabled={!fits}>
        Save
      </Button>
      <Button action="close" onClick={onClose}>
        Leave it
      </Button>
    </form>
  );
}

function Note({ rhythm }: { rhythm: Person["keep_in_touch"] }) {
  const format = useFormat();
  if (!rhythm) return "Off. With a rhythm, I remind you when it has been that long";
  const next = `${everyWords(rhythm.every_days)}. Next on ${format.shortDay(`${rhythm.next_on}T12:00:00`)}`;
  if (rhythm.item_id === null) return next;
  return (
    <>
      {next}.{" "}
      <Link className="link" to="/projects/$itemId" params={{ itemId: rhythm.item_id }}>
        Open the follow-up
      </Link>
    </>
  );
}

export function KeepInTouch({ person: { id, keep_in_touch: rhythm } }: { person: Person }) {
  const writes = usePeopleWrites();
  const { busy, refused, send } = useSending();
  const [asking, setAsking] = useState(false);
  // Always there, so the focus stays here when the button pressed leaves
  const other = useRef<HTMLButtonElement>(null);
  const choose = async (days: number | null) => {
    if (busy || !(await send(() => writes.keepInTouch(id, days)))) return;
    setAsking(false);
    other.current?.focus();
  };
  const another = (
    <Button
      key="another"
      ref={other}
      action="edit"
      small
      aria-label={rhythm ? "Change how often to keep in touch" : "Another rhythm"}
      aria-expanded={asking}
      onClick={() => {
        setAsking(!asking);
      }}
    >
      {rhythm ? "Change" : "Another"}
    </Button>
  );
  return (
    <>
      <Lines>
        <Line
          wrap
          main="Keep in touch"
          note={<Note rhythm={rhythm} />}
          end={
            rhythm ? (
              <>
                {another}
                <Button
                  action="close"
                  small
                  aria-label="Stop keeping in touch"
                  onClick={() => void choose(null)}
                >
                  Stop
                </Button>
              </>
            ) : (
              <>
                <Button
                  action="remind"
                  small
                  aria-label={`Keep in touch ${everyWords(USUAL).toLowerCase()}`}
                  onClick={() => void choose(USUAL)}
                >
                  {everyWords(USUAL)}
                </Button>
                {another}
              </>
            )
          }
        />
      </Lines>
      {asking && (
        <Another
          onSave={(days) => void choose(days)}
          onClose={() => {
            setAsking(false);
          }}
        />
      )}
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}
