// Changing a trip: its place, its days by home's clock, and where you stay. On its page, and on its project's.

import { type SubmitEvent, useId, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { ApiError } from "@/api/client";
import { cityOf, timeZones } from "@/lib/time-zones";
import { type Away, type Changes, useTripWrites } from "./data";
import { daysAway } from "./words";
import { useHomeFormat } from "./zones";

interface Values {
  place: string;
  zone: string;
  first: string;
  last: string;
  address: string;
  bike: boolean;
  homeTime: boolean;
}

/** Only what you changed. */
function changesOf(was: Values, now: Values): Changes {
  const changes: Changes = {};
  if (now.place.trim() !== was.place) changes.place = now.place.trim();
  if (now.zone !== was.zone) changes.time_zone = now.zone;
  if (now.first !== was.first) changes.first_day = now.first;
  if (now.last && now.last !== was.last) changes.last_day = now.last;
  if (now.address.trim() !== was.address) changes.base_address = now.address.trim() || null;
  if (now.bike !== was.bike) changes.bike = now.bike;
  if (now.homeTime !== was.homeTime) changes.home_time = now.homeTime;
  return changes;
}

function useTripForm(trip: Away, onDone: () => void) {
  const home = useHomeFormat();
  const { change } = useTripWrites(trip.id);
  const [was] = useState<Values>(() => {
    const { first, last } = daysAway(home, trip);
    return {
      place: trip.place,
      zone: trip.time_zone,
      first,
      last: last ?? "",
      address: trip.base_address ?? "",
      bike: trip.bike,
      homeTime: trip.home_time,
    };
  });
  const [values, setValues] = useState(was);
  const [failed, setFailed] = useState<string | null>(null);
  const save = (event: SubmitEvent) => {
    event.preventDefault();
    const changes = changesOf(was, values);
    if (!Object.keys(changes).length) {
      onDone();
      return;
    }
    change(changes).then(onDone, (error: unknown) => {
      const order = error instanceof ApiError && error.code === "ends_before_it_starts";
      setFailed(order ? "A trip ends after it starts." : "I couldn't save these. Try again.");
    });
  };
  const set = (more: Partial<Values>) => {
    setValues({ ...values, ...more });
  };
  return { values, set, save, failed };
}

function Zone({ value, onValue }: { value: string; onValue: (zone: string) => void }) {
  const id = useId();
  const all = timeZones();
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        Time zone
      </label>
      <select
        id={id}
        value={value}
        onChange={(event) => {
          onValue(event.target.value);
        }}
      >
        {(all.includes(value) ? all : [value, ...all]).map((zone) => (
          <option key={zone} value={zone}>
            {cityOf(zone)}
          </option>
        ))}
      </select>
    </div>
  );
}

function Switched(props: { label: string; on: boolean; onSwitch: (on: boolean) => void }) {
  return (
    <label className="allow">
      <input
        type="checkbox"
        checked={props.on}
        onChange={(event) => {
          props.onSwitch(event.target.checked);
        }}
      />
      {props.label}
    </label>
  );
}

export function TripForm({ trip, onDone }: { trip: Away; onDone: () => void }) {
  const { values, set, save, failed } = useTripForm(trip, onDone);
  return (
    <form className="grid gap-3" aria-label="The trip" onSubmit={save}>
      <Field
        label="Place"
        value={values.place}
        required
        maxLength={80}
        onChange={(event) => {
          set({ place: event.target.value });
        }}
      />
      <Zone
        value={values.zone}
        onValue={(zone) => {
          set({ zone });
        }}
      />
      <Field
        label="You leave on"
        type="date"
        value={values.first}
        required
        onChange={(event) => {
          set({ first: event.target.value });
        }}
      />
      <Field
        label="You are back on"
        type="date"
        value={values.last}
        required={trip.ends_at !== null}
        min={values.first}
        onChange={(event) => {
          set({ last: event.target.value });
        }}
      />
      <Field
        label="Where you stay"
        value={values.address}
        maxLength={500}
        autoComplete="off"
        onChange={(event) => {
          set({ address: event.target.value });
        }}
      />
      <Switched
        label="I have a bike there"
        on={values.bike}
        onSwitch={(bike) => {
          set({ bike });
        }}
      />
      <Switched
        label="Keep home time there"
        on={values.homeTime}
        onSwitch={(homeTime) => {
          set({ homeTime });
        }}
      />
      {failed && <Warning>{failed}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm">
          Save
        </Button>
        <Button action="close" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
