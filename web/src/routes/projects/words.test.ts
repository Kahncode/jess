import { expect, it } from "vitest";

import { Formatter } from "@/lib/format";
import { item } from "@/test/items";
import { dueDay, progressLine, takesWords } from "./words";

it.each([
  [null, null, null],
  [30, null, "30 min"],
  [30, 30, "30 min"],
  [30, 45, "45 min. You said 30 min"],
])("says both lengths only when they differ: you %s, planned %s", (said, planned, words) => {
  expect(takesWords({ estimate_min: said, planned_min: planned })).toBe(words);
});

const progress = {
  done: 3,
  total: 9,
  open: 6,
  estimate_done_min: 60,
  estimate_total_min: 900,
  share_done: 0.07,
  done_last_7_days: 2,
  done_last_30_days: 5,
  grew_min: 120,
};
const NOW = new Date("2026-12-17T12:00:00Z");

it.each([
  ["a new project", "finite", "2026-12-01", "2 h more to do than after its first week."],
  ["an older one", "finite", "2026-09-01", "2 h more to do than four weeks ago."],
  ["an ongoing one", "ongoing", "2026-09-01", null],
] as const)("says what the backlog of %s grew by", (_, kind, day, note) => {
  const project = item("p", { done_kind: kind, created_at: `${day}T00:00:00Z`, progress });
  expect(progressLine(project, NOW)?.note ?? null).toBe(note);
});

// 25 hours apart: whatever the device's clock, its noon is another day in one of them
it.each(["Pacific/Kiritimati", "Pacific/Pago_Pago"])(
  "names a due day by the clock of %s",
  (zone) => {
    expect(dueDay(new Formatter("en-GB", zone), "2026-12-22", NOW)).toBe("Tuesday");
  },
);
