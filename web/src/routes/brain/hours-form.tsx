// When a person can be reached, being changed (jess-brain-2-forms.js): their days, hours and time zone, and other hours
// on some days. The dates with hours of their own, which it doesn't show, stay.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import type { Person } from "@/routes/people/data";
import { zoneText } from "@/routes/people/words";
import { usePeopleWrites, useSending } from "@/routes/people/writes";
import { type OpenTimes, openTimesOf, USUAL, weeklyOf } from "@/routes/projects/when/opening";
import { OneOpen } from "@/routes/projects/when/opening-fields";
import { ZoneSelect } from "@/routes/settings/zone-select";
import { useFocusInside } from "@/shell/focus";

interface Draft {
  open: OpenTimes[];
  zone: string;
}

function draftOf({ hours }: Person, yours: string): Draft {
  const open = hours ? openTimesOf(hours.hours) : [];
  return { open: open.length ? open : [USUAL], zone: hours?.time_zone ?? yours };
}

function Zone(props: { zone: string; yours: string; onChange: (zone: string) => void }) {
  const { zone, yours, onChange } = props;
  const [changing, setChanging] = useState(false);
  if (changing) return <ZoneSelect label="Their time zone" value={zone} onChange={onChange} />;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="small muted">{zoneText(zone, yours) ?? "Your time"}</span>
      <Button
        action="edit"
        small
        aria-label="Change their time zone"
        onClick={() => {
          setChanging(true);
        }}
      >
        Change
      </Button>
    </div>
  );
}

function Times({ open, onChange }: { open: OpenTimes[]; onChange: (open: OpenTimes[]) => void }) {
  return open.map((each, at) => (
    <OneOpen
      key={at}
      open={each}
      name={at ? `Other hours, ${String(at)} of ${String(open.length - 1)}` : "Hours"}
      onChange={(next) => {
        onChange(open.map((one, i) => (i === at ? next : one)));
      }}
      // The first stays: with no hours at all, it is Any time
      onRemove={
        at
          ? () => {
              onChange(open.filter((_, i) => i !== at));
            }
          : undefined
      }
    />
  ));
}

export function HoursForm(props: { person: Person; yours: string; onClose: () => void }) {
  const { person, yours, onClose } = props;
  const form = useFocusInside();
  const writes = usePeopleWrites();
  const { busy, refused, setRefused, send } = useSending();
  const [draft, setDraft] = useState(() => draftOf(person, yours));
  const closeOnce = async (write: () => Promise<unknown>) => {
    if (await send(write)) onClose();
  };
  const save = (event: SubmitEvent) => {
    event.preventDefault();
    if (busy) return;
    const weekly = weeklyOf(draft.open);
    if (typeof weekly === "string") {
      setRefused(weekly);
      return;
    }
    const hours = { weekly, dates: person.hours?.hours.dates ?? [] };
    void closeOnce(() => writes.setHours(person.id, { time_zone: draft.zone, hours }));
  };
  return (
    <form
      ref={form}
      className="card"
      aria-label={`When ${person.name} can be reached`}
      onSubmit={save}
      noValidate
    >
      <Times
        open={draft.open}
        onChange={(open) => {
          setDraft({ ...draft, open });
        }}
      />
      <Zone
        zone={draft.zone}
        yours={yours}
        onChange={(zone) => {
          setDraft({ ...draft, zone });
        }}
      />
      <div>
        <Button
          action="add"
          small
          onClick={() => {
            setDraft({ ...draft, open: [...draft.open, { ...USUAL, days: [] }] });
          }}
        >
          Other hours on some days
        </Button>
      </div>
      {refused && <Warning>{refused}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm" disabled={busy}>
          Save
        </Button>
        {person.hours && (
          <Button
            action="delete"
            disabled={busy}
            onClick={() => void closeOnce(() => writes.anyTime(person.id))}
          >
            Any time
          </Button>
        )}
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
