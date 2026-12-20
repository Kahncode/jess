// Settings, You (setup-you.js): your name, home address and home time zone, and beside them the onboarding's Setup
// part (setup.tsx).

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { deviceTimeZone } from "@/lib/format";
import { Section } from "@/routes/settings/parts";
import { refusalText, type Settings, useChangeSettings } from "@/routes/settings/data";
import { SetupPart } from "@/routes/settings/setup";
import { ZoneSelect } from "@/routes/settings/zone-select";
import { settingsQuery } from "@/shell/queries";

/** The form's values, from the settings, and Save. */
function useAboutYou(settings: Settings) {
  const change = useChangeSettings();
  const [name, setName] = useState(settings.name ?? "");
  const [place, setPlace] = useState(settings.home_place ?? "");
  const [zone, setZone] = useState(
    settings.home_time_zone ?? settings.time_zone ?? deviceTimeZone(),
  );
  const [refused, setRefused] = useState("");
  const save = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setRefused("");
    change({
      name: name.trim() || null,
      home_place: place.trim() || null,
      home_time_zone: zone,
    }).catch((error: unknown) => {
      setRefused(refusalText(error, {}));
    });
  };
  return { name, setName, place, setPlace, zone, setZone, refused, save };
}

function AboutYou({ settings }: { settings: Settings }) {
  const { name, setName, place, setPlace, zone, setZone, refused, save } = useAboutYou(settings);
  return (
    <Section title="About you" sub="Your address tells me how long it takes to get places.">
      <form className="grid gap-3" onSubmit={save}>
        <Field
          label="Name"
          value={name}
          maxLength={100}
          autoComplete="name"
          onChange={(event) => {
            setName(event.target.value);
          }}
        />
        <Field
          label="Home address"
          value={place}
          maxLength={500}
          autoComplete="street-address"
          onChange={(event) => {
            setPlace(event.target.value);
          }}
        />
        <ZoneSelect value={zone} onChange={setZone} />
        <div>
          <Button action="confirm" type="submit">
            Save
          </Button>
        </div>
        {refused && (
          <p className="small" role="alert">
            {refused}
          </p>
        )}
      </form>
    </Section>
  );
}

export function YouPage() {
  const { data: settings } = useQuery(settingsQuery);
  return (
    <div className="two">
      {/* Mounted once the settings are read, so the fields start from them, and again whenever
          they change (an Undo, another device), so Save never reapplies a change undone */}
      {settings && (
        <AboutYou
          key={JSON.stringify([settings.name, settings.home_place, settings.home_time_zone])}
          settings={settings}
        />
      )}
      <SetupPart />
    </div>
  );
}
