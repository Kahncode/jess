// Getting around (tech §3.7, setup-rules.js): which way you go, and the time it takes beside the route. Each choice
// saves at once.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { LinkButton } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { length } from "@/routes/projects/words";
import { MAPS_SETUP, secretsQuery } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { useFormat } from "@/shell/format";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

type TravelRules = Schemas["TravelRules"];

const travelQuery = liveQuery({
  queryKey: ["travel-rules"],
  queryFn: async () => dataOf(await api.GET("/api/travel-rules")),
  tables: ["travel_rules"],
});

const MODES: [Schemas["TravelMode"], string][] = [
  ["bike", "Bike"],
  ["transit", "Public transport"],
  ["driving", "Car"],
  ["walking", "On foot"],
  ["taxi", "Taxi"],
];
const MINUTES = [0, 5, 10, 15, 20, 30, 45, 60];
const KILOMETERS = [1, 2, 3, 5, 8, 10, 15, 20, 30, 50];
const WALKS = [0, 1, 2, 3, 4, 5];

function Pick({
  label,
  value,
  options,
  onPick,
}: {
  label: string;
  value: string;
  options: [string, string][];
  onPick: (value: string) => void;
}) {
  return (
    <select
      className="btn sm num"
      aria-label={label}
      value={value}
      onChange={(event) => {
        onPick(event.target.value);
      }}
    >
      {options.map(([id, name]) => (
        <option key={id} value={id}>
          {name}
        </option>
      ))}
    </select>
  );
}

/** The usual numbers, with the one it has now. */
function numbers(usual: number[], now: number, text: (value: number) => string) {
  return [...new Set([...usual, now])]
    .sort((a, b) => a - b)
    .map((value): [string, string] => [String(value), text(value)]);
}

function useTravel() {
  const { data } = useQuery(travelQuery);
  const queryClient = useQueryClient();
  const write = useWrite();
  const [refused, setRefused] = useState("");
  const change = async (changes: Partial<TravelRules>) => {
    setRefused("");
    queryClient.setQueryData(travelQuery.queryKey, (now) => now && { ...now, ...changes });
    try {
      await write((init) =>
        // Only what is given changes: the API's defaults never apply to the others
        api.PATCH("/api/travel-rules", { body: changes as TravelRules, ...init }),
      );
    } catch (error) {
      setRefused(refusalText(error, {}));
    }
    void queryClient.invalidateQueries({ queryKey: travelQuery.queryKey });
  };
  return { travel: data, refused, change };
}

function NoKey() {
  const router = useRouter();
  const { data: secrets } = useQuery(secretsQuery);
  if (!secrets || secrets.some(({ kind }) => kind === "maps_key")) return null;
  return (
    <p>
      To know how long a trip takes, I need a Google Maps key.{" "}
      <LinkButton onClick={() => void router.navigate({ href: MAPS_SETUP })}>Set it up</LinkButton>
    </p>
  );
}

interface LineProps {
  travel: TravelRules;
  onChange: (changes: Partial<TravelRules>) => void;
}

function ModeLine({
  travel,
  onChange,
  name,
  main,
}: LineProps & { name: "city_mode" | "away_mode"; main: string }) {
  return (
    <Line
      main={main}
      end={
        <Pick
          label={main}
          value={travel[name]}
          options={MODES}
          onPick={(mode) => {
            const found = MODES.find(([id]) => id === mode);
            if (found) onChange({ [name]: found[0] });
          }}
        />
      }
    />
  );
}

function NumberLine({
  travel,
  onChange,
  name,
  main,
  note,
}: LineProps & {
  name: Exclude<keyof TravelRules, "city_mode" | "away_mode">;
  main: string;
  note?: string;
}) {
  const format = useFormat();
  const far = (value: number) => (value ? format.distance(value * 1000) : "Never");
  const now = travel[name];
  const options = name.endsWith("_minutes")
    ? numbers(MINUTES, now, length)
    : numbers(name === "walking_up_to_km" ? WALKS : KILOMETERS, now, far);
  return (
    <Line
      main={main}
      note={note}
      end={
        <Pick
          label={main}
          value={String(now)}
          options={options}
          onPick={(value) => {
            onChange({ [name]: Number(value) });
          }}
        />
      }
    />
  );
}

export function GettingAround() {
  const { travel, refused, change } = useTravel();
  const format = useFormat();
  if (!travel) return null;
  const props = { travel, onChange: (changes: Partial<TravelRules>) => void change(changes) };
  const upTo = format.distance(travel.city_mode_up_to_km * 1000);
  return (
    <>
      <NoKey />
      {refused && <Warning>{refused}</Warning>}
      <Lines>
        <ModeLine {...props} name="city_mode" main="In your city" />
        <ModeLine {...props} name="away_mode" main={`Further than ${upTo}`} />
        <Line main="When nothing else gets there in time" end="Taxi" />
        <NumberLine {...props} name="bike_parking_minutes" main="Time to park the bike" />
        <NumberLine {...props} name="taxi_pickup_minutes" main="Time a taxi takes to come" />
        <NumberLine
          {...props}
          name="city_radius_km"
          main="How far your city goes"
          note="From home, in a straight line"
        />
        <NumberLine {...props} name="city_mode_up_to_km" main="How far you go that way" />
        <NumberLine {...props} name="walking_up_to_km" main="Walk instead of a taxi, up to" />
      </Lines>
    </>
  );
}
