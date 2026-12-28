// The time zones by name, in a select: the home one in Settings, You, and the device's in the onboarding.

import { useId, useMemo } from "react";

import { timeZones } from "@/lib/time-zones";
import { useFormat } from "@/shell/format";

/** Every time zone, by name, the one chosen first among them. */
function useZones(chosen: string) {
  const format = useFormat();
  return useMemo(() => {
    const zones = timeZones().includes(chosen) ? timeZones() : [chosen, ...timeZones()];
    return zones
      .map((zone) => ({ zone, name: format.zoneName(zone) }))
      .sort((a, b) => a.name.localeCompare(b.name));
  }, [chosen, format]);
}

/** The time zones by name, in a select: the home one in Settings, the device's in the onboarding. */
export function ZoneSelect({
  label = "Home time zone",
  value,
  onChange,
}: {
  label?: string;
  value: string;
  onChange: (zone: string) => void;
}) {
  const id = useId();
  const zones = useZones(value);
  return (
    <div className="grid gap-1">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <select
        id={id}
        className="field"
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      >
        {zones.map(({ zone, name }) => (
          <option key={zone} value={zone}>
            {name}
          </option>
        ))}
      </select>
    </div>
  );
}
