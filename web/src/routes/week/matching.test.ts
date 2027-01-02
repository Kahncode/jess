import { expect, it } from "vitest";

import { LISBON } from "@/test/trips";
import type { Entry, TimeOff } from "./arrange";
import { fadedOf } from "./matching";

const OFF: TimeOff = {
  why: "time_off",
  title: "Ski week",
  events: ["ski"],
  spaces: ["Work"],
  space_ids: ["w"],
  starts_at: "2026-12-21T00:00:00Z",
  ends_at: "2026-12-26T00:00:00Z",
};
const BANDS: Entry[] = [
  { kind: "away", id: "trip", away: LISBON },
  { kind: "off", id: "off", off: OFF },
];

it.each([
  ["its space", { space: "w" }, [], ["trip"]],
  ["another space", { space: "p" }, [], ["trip", "off"]],
  ["the trip's project", { project: LISBON.project_id }, [], ["off"]],
  ["what finds the project", { label: "l" }, [LISBON.project_id], ["off"]],
])("fades a trip and time off by %s", (_, filter, found: string[], faded) => {
  expect([...fadedOf(BANDS, filter, (id) => found.includes(id))]).toEqual(faded);
});
