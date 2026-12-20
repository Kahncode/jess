// Onboarding, About you (setup-onboarding-1.js): your name, home address and time zone, the zone read from this device.
// Going through it again shows what is there; Continue writes only what changed.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Field } from "@/components/field";
import { Card, Warning } from "@/components/surfaces";
import { deviceTimeZone } from "@/lib/format";
import { refusalText, type Settings, useChangeSettings } from "@/routes/settings/data";
import { ZoneSelect } from "@/routes/settings/zone-select";
import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";
import { settingsQuery } from "@/shell/queries";

function AboutYouForm({ settings }: { settings: Settings }) {
  const { next } = useStep();
  const change = useChangeSettings();
  const [name, setName] = useState(settings.name ?? "");
  const [place, setPlace] = useState(settings.home_place ?? "");
  const [zone, setZone] = useState(settings.home_time_zone ?? deviceTimeZone());
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setRefused("");
    change({ name: name.trim(), home_place: place.trim() || null, home_time_zone: zone })
      .then(next)
      .catch((error: unknown) => {
        setRefused(refusalText(error, {}));
      })
      .finally(() => {
        setBusy(false);
      });
  };

  return (
    <form className="contents" onSubmit={submit}>
      <Say title="What should I call you?">
        Your address tells me how long it takes to get places.
      </Say>
      {refused && <Warning>{refused}</Warning>}
      <Card>
        <Field
          label="Name"
          placeholder="The name you like to hear"
          value={name}
          maxLength={100}
          autoComplete="name"
          required
          autoFocus
          onChange={(event) => {
            setName(event.target.value);
          }}
        />
        <Field
          label="Home address"
          placeholder="Street and city"
          value={place}
          maxLength={500}
          autoComplete="street-address"
          onChange={(event) => {
            setPlace(event.target.value);
          }}
        />
        <ZoneSelect
          label={settings.home_time_zone ? "Home time zone" : "Time zone, from this device"}
          value={zone}
          onChange={setZone}
        />
      </Card>
      <StepEnd go="Continue" busy={busy} />
    </form>
  );
}

export function AboutYouStep() {
  const { data: settings } = useQuery(settingsQuery);
  return settings ? <AboutYouForm settings={settings} /> : null;
}
