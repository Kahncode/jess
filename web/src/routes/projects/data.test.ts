import { describe, expect, it } from "vitest";

import { arrange, endOfMonth } from "@/routes/projects/data";
import type { ProjectsSearch } from "@/routes/projects/search";
import { item } from "@/test/items";

const LABEL = {
  id: "home",
  name: "Home",
  state: "in_use",
  created_at: "2026-12-01T00:00:00Z",
} as const;
const ITEMS = [
  item("Workshop", { preset: "project" }),
  item("Slides", { parent_id: "Workshop", owner: "jess", due: "2026-12-31" }),
  // A task inside a task: in its project's group
  item("Outline", { parent_id: "Slides", status: "waiting", due: "2026-11-02" }),
  item("Empty project", { preset: "project" }),
  item("Boiler", { space_id: "home", labels: [LABEL], due: "2027-01-01" }),
  item("Old", { status: "done" }),
  item("Run 10 km", { preset: "goal", space_id: "home" }),
];

const context = (search: ProjectsSearch, more: { space?: string; kept?: string[] } = {}) => ({
  search,
  space: more.space ?? null,
  monthEnd: endOfMonth("2026-12-17"),
  kept: new Set(more.kept ?? []),
});

const shown = (search: ProjectsSearch, more?: { space?: string; kept?: string[] }) => {
  const found = arrange(ITEMS, context(search, more));
  return [
    ...found.groups.map(
      (g) => `${g.project?.id ?? "alone"}: ${g.rows.map((r) => r.id).join(", ")}`,
    ),
    ...found.goals.map((g) => `goal ${g.id}`),
  ];
};

describe("the list", () => {
  it.each<[string, ProjectsSearch, { space?: string; kept?: string[] } | undefined, string[]]>([
    [
      "groups the open tasks by their nearest project, empty projects and goals included",
      {},
      undefined,
      ["Workshop: Slides, Outline", "Empty project: ", "alone: Boiler", "goal Run 10 km"],
    ],
    [
      "keeps a task ticked while shown where it is",
      {},
      { kept: ["Old"] },
      ["Workshop: Slides, Outline", "Empty project: ", "alone: Boiler, Old", "goal Run 10 km"],
    ],
    ["shows the space chosen", {}, { space: "home" }, ["alone: Boiler", "goal Run 10 km"]],
    [
      "finds what is under a project at any depth",
      { project: "Workshop" },
      undefined,
      ["Workshop: Slides, Outline"],
    ],
    ["finds a label", { label: "home" }, undefined, ["alone: Boiler"]],
    ["finds who does it", { who: "jess" }, undefined, ["Workshop: Slides"]],
    ["finds a status, closed ones too", { status: "done" }, undefined, ["alone: Old"]],
    ["Waiting on someone", { view: "waiting" }, undefined, ["Workshop: Outline"]],
    ["Jess is doing", { view: "jess" }, undefined, ["Workshop: Slides"]],
    ["Due this month, overdue included", { view: "due" }, undefined, ["Workshop: Slides, Outline"]],
    ["nothing when nothing matches", { who: "together" }, undefined, []],
  ])("%s", (_, search, more, expected) => {
    expect(shown(search, more)).toEqual(expected);
  });

  it("counts each view's open tasks in the space shown, whatever the other filters", () => {
    expect(arrange(ITEMS, context({ who: "together" })).counts).toEqual({
      all: 3,
      waiting: 1,
      jess: 1,
      due: 2,
    });
  });

  it("ends the month on its last day, in a leap year too", () => {
    expect([endOfMonth("2026-12-17"), endOfMonth("2028-02-03")]).toEqual([
      "2026-12-31",
      "2028-02-29",
    ]);
  });
});
