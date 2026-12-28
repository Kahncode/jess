// "They are open" (plan-item-1-when.js): the other side's opening hours, in their time zone, with the same times on your
// clock when it differs. They are the place's when there is one, so they count for every task there.

import { useId, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { minutesAhead } from "@/lib/time-zones";
import { DayPicks, TimeFields } from "@/routes/windows/fields";
import { pressed } from "@/routes/windows/typed";
import { MODES } from "@/routes/rules/words";
import { ZoneSelect } from "@/routes/settings/zone-select";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import { placeText } from "../places";
import type { CanHappen } from "./data";
import { type Draft, reachedOf } from "./draft";
import { type OpenTimes, openText, openTimesOf, USUAL, yourTimes } from "./opening";

type SetDraft = (changes: Partial<Draft>) => void;

/** The same two times on some days. */
export function OneOpen(props: {
  open: OpenTimes;
  name: string;
  onChange: (next: OpenTimes) => void;
  /** Left out when it can't be the one to go. */
  onRemove?: (() => void) | undefined;
}) {
  const { open, name, onChange, onRemove } = props;
  return (
    <div className="grid gap-2" role="group" aria-label={name}>
      <DayPicks
        label="On"
        chosen={open.days}
        onToggle={(day) => {
          onChange({ ...open, days: pressed(open.days, day) });
        }}
      />
      <div className="flex flex-wrap items-end gap-3">
        <TimeFields
          times={open.times}
          onChange={(times) => {
            onChange({ ...open, times });
          }}
        />
        {onRemove && (
          <Button action="delete" onClick={onRemove}>
            Remove
          </Button>
        )}
      </div>
    </div>
  );
}

function Fields({ draft, change }: { draft: Draft; change: SetDraft }) {
  const { open, zone } = draft;
  return (
    <div className="grid gap-4">
      {open.map((each, at) => (
        <OneOpen
          key={at}
          open={each}
          name={open.length > 1 ? `Open, ${String(at + 1)} of ${String(open.length)}` : "Open"}
          onChange={(next) => {
            change({ open: open.map((one, i) => (i === at ? next : one)) });
          }}
          onRemove={() => {
            change({ open: open.filter((_, i) => i !== at) });
          }}
        />
      ))}
      <div>
        <Button
          action="add"
          small
          onClick={() => {
            const next = open.length ? { ...USUAL, days: [] } : USUAL;
            change({ open: [...open, next] });
          }}
        >
          {open.length ? "Add other hours" : "Add their hours"}
        </Button>
      </div>
      {open.length > 0 && (
        <ZoneSelect
          label="Their time zone"
          value={zone}
          onChange={(next) => {
            change({ zone: next });
          }}
        />
      )}
    </div>
  );
}

/** Whose hours they are, and in which time zone when it isn't yours. */
function noteText(item: Detail, found: CanHappen, draft: Draft, zoneName: string | null): string {
  // Not Google's name, which would need "Google Maps" beside it
  const place =
    item.place && (item.place.source === "google" ? "this place" : placeText(item.place));
  let whose = "Their hours, for this task only.";
  // Its own still count while its place has none, until they are changed here
  if (place && reachedOf(found)?.item_id && !draft.opened)
    whose += ` Change them here, and they become the hours of ${place}, for every task there.`;
  else if (place) whose = `The hours of ${place}: they count for every task there.`;
  return `${whose} ${zoneName ? `In ${zoneName}.` : "In their time zone, the same as yours."}`;
}

/** The hours of its kind of work, which count too: they are for every task of that kind, so they aren't changed here. */
function OfItsKind({ found, yours }: { found: CanHappen; yours: string }) {
  const format = useFormat();
  const kind = found.theirs.find(({ mode }) => mode);
  if (!kind?.mode) return null;
  const ahead = minutesAhead(yours, kind.time_zone);
  const text = openTimesOf(kind.hours)
    .map((each) => [openText(format, each), ahead ? yourTimes(format, each, ahead) : null])
    .map((words) => words.filter(Boolean).join(", "))
    .join("; ");
  return (
    <span className="small muted">
      {`Hours for ${MODES[kind.mode].toLowerCase()}, set for every task of that kind: ${text}.`}
    </span>
  );
}

/** `yours`: your time zone. */
export function OpeningFields({
  item,
  found,
  draft,
  set,
  yours,
}: {
  item: Detail;
  found: CanHappen;
  draft: Draft;
  set: SetDraft;
  yours: string;
}) {
  const format = useFormat();
  const id = useId();
  const [editing, setEditing] = useState(false);
  const ahead = draft.open.length ? minutesAhead(yours, draft.zone) : 0;
  const shown = draft.open.map((each) => ({
    text: openText(format, each) ?? "Not finished",
    yours: ahead ? yourTimes(format, each, ahead) : null,
  }));
  return (
    <div className="p-field" role="group" aria-labelledby={id}>
      <span className="label" id={id}>
        They are open
      </span>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="btn sm num p-value"
          aria-expanded={editing}
          onClick={() => {
            setEditing(!editing);
          }}
        >
          <span>{shown.map(({ text }) => text).join("; ") || "At any time"}</span>
          <Icon name="down" />
        </button>
        {ahead !== 0 && (
          <span className="small num">{shown.flatMap((each) => each.yours ?? []).join("; ")}</span>
        )}
      </div>
      {editing && (
        <Fields
          draft={draft}
          change={(changes) => {
            set({ ...changes, opened: true });
          }}
        />
      )}
      <span className="small muted">
        {noteText(item, found, draft, ahead ? format.zoneName(draft.zone) : null)}
      </span>
      <OfItsKind found={found} yours={yours} />
    </div>
  );
}
