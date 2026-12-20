// Dates, times and amounts, on Settings, Keys and formats (setup-keys.js): the region they are written as in, with
// examples. Changing it rewrites every date and amount on every screen at once (src/shell/format.tsx).

import { useQuery } from "@tanstack/react-query";
import { useId } from "react";

import { useChangeSettings } from "@/routes/settings/data";
import { Section } from "@/routes/settings/parts";
import { useFormat } from "@/shell/format";
import { settingsQuery } from "@/shell/queries";

const REGIONS: Record<string, string> = {
  "": "Same as this browser",
  FR: "France",
  DE: "Germany",
  NL: "Netherlands",
  GB: "United Kingdom",
  SE: "Sweden",
  CA: "Canada",
  US: "United States",
};
const WEEKDAYS = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function Examples() {
  const format = useFormat();
  // Thursday 17/12/26, 14:30, here
  const at = new Date(2026, 11, 17, 14, 30);
  const examples: [string, string][] = [
    ["Date", format.date(at)],
    ["In a list", format.shortDay(at)],
    ["Time", format.time(at)],
    ["Amount", format.amount(1470.5, "EUR")],
    ["Week starts", WEEKDAYS[format.firstDayOfWeek()] ?? "Monday"],
  ];
  return (
    <dl className="facts">
      {examples.map(([name, value]) => (
        <div key={name} className="contents">
          <dt>{name}</dt>
          <dd className="num">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function FormatsSection() {
  const { data: settings } = useQuery(settingsQuery);
  const change = useChangeSettings();
  const id = useId();
  const region = settings?.region_override ?? "";
  const regions = region in REGIONS ? REGIONS : { ...REGIONS, [region]: region };
  return (
    <Section
      title="Dates, times and amounts"
      sub="Follows your browser. Change it only if the examples look wrong."
    >
      <div className="grid gap-1">
        <label className="label" htmlFor={id}>
          Written as in
        </label>
        <select
          id={id}
          className="field"
          value={region}
          onChange={(event) => {
            void change({ region_override: event.target.value || null }).catch(() => undefined);
          }}
        >
          {Object.entries(regions).map(([code, name]) => (
            <option key={code} value={code}>
              {name}
            </option>
          ))}
        </select>
      </div>
      <Examples />
    </Section>
  );
}
