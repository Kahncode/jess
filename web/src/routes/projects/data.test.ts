import { describe, expect, it } from "vitest";

import { arrange, countTasks } from "@/routes/projects/data";
import { endOfMonth, type Filter } from "@/routes/views/filter";
import { item } from "@/test/items";

const LABEL = {
  id: "home",
  name: "Home",
  state: "in_use",
  created_at: "2026-12-01T00:00:00Z",
} as const;
const planned = (starts_at: string | null, on_date: string | null, ...window_ids: string[]) => ({
  planned: { starts_at, on_date, window_ids },
});
const ITEMS = [
  item("Workshop", { preset: "project", serves: ["Talk well"] }),
  item("Slides", { parent_id: "Workshop", owner: "jess", due: "2026-12-31" }),
  // A task inside a task: in its project's group
  item("Outline", { parent_id: "Slides", status: "waiting", due: "2026-11-02" }),
  item("Empty project", { preset: "project" }),
  item("Boiler", {
    space_id: "home",
    labels: [LABEL],
    due: "2027-01-01",
    ...planned("2026-12-17T19:30:00Z", null, "evenings"),
  }),
  item("Parcel", planned(null, "2026-12-18")),
  item("Old", { status: "done" }),
  item("Run 10 km", { preset: "goal", space_id: "home" }),
  item("Talk well", { preset: "objective", parent_id: "Run 10 km" }),
];

const DATES = {
  today: "2026-12-17",
  monthEnd: endOfMonth("2026-12-17"),
  dayOf: (at: string) => at.slice(0, 10),
};

const shown = (filter: Filter, kept: string[] = []) => {
  const found = arrange(ITEMS, { filter, dates: DATES, kept: new Set(kept) });
  return [
    ...found.groups.map(
      (g) => `${g.project?.id ?? "alone"}: ${g.rows.map((r) => r.id).join(", ")}`,
    ),
    ...found.goals.map((g) => `goal ${g.id}`),
  ];
};

const WHOLE = ["Workshop: Slides, Outline", "Empty project: "];
const GOALS = ["goal Run 10 km", "goal Talk well"];

describe("the list", () => {
  it.each<[string, Filter, string[], string[]?]>([
    [
      "groups the open tasks by their nearest project, empty projects and goals included",
      {},
      [...WHOLE, "alone: Boiler, Parcel", ...GOALS],
    ],
    [
      "keeps a task ticked while shown where it is",
      {},
      [...WHOLE, "alone: Boiler, Parcel, Old", ...GOALS],
      ["Old"],
    ],
    ["shows the space chosen", { space: "home" }, ["alone: Boiler", "goal Run 10 km"]],
    [
      "finds what is under a project at any depth",
      { project: "Workshop" },
      ["Workshop: Slides, Outline"],
    ],
    ["finds a label", { label: "home" }, ["alone: Boiler"]],
    ["finds who does it", { who: "jess" }, ["Workshop: Slides"]],
    ["finds a status, closed ones too", { status: "done" }, ["alone: Old"]],
    ["finds what is planned in a window", { window: "evenings" }, ["alone: Boiler"]],
    [
      "finds what serves a goal, or what is under it, at any depth",
      { goal: "Run 10 km" },
      ["Workshop: Slides, Outline"],
    ],
    ["finds what is due this month, overdue included", { due: "this_month" }, WHOLE.slice(0, 1)],
    ["finds what is planned today", { planned: "today" }, ["alone: Boiler"]],
    ["finds nothing of Jess's or that waits without a time", { planned: "no_time" }, []],
    ["finds what all the filters set find", { label: "home", who: "jess" }, []],
  ])("%s", (_, filter, expected, kept) => {
    expect(shown(filter, kept)).toEqual(expected);
  });

  it("counts the open tasks each filter finds", () => {
    const filters: Filter[] = [{}, { space: "home" }, { status: "waiting" }];
    expect(countTasks(ITEMS, filters, DATES)).toEqual([4, 1, 1]);
  });

  it("ends the month on its last day, in a leap year too", () => {
    expect([endOfMonth("2026-12-17"), endOfMonth("2028-02-03")]).toEqual([
      "2026-12-31",
      "2028-02-29",
    ]);
  });
});
