import { describe, expect, it } from "vitest";

import { type Pick, picked, readLine, suggest } from "@/lib/shortcuts";

const NAMES = {
  projects: [
    { id: "home", name: "Home" },
    { id: "repairs", name: "Home repairs" },
    { id: "ski", name: "Séjour ski" },
  ],
  labels: [{ id: "health", name: "Health" }],
};
const offered = (text: string) =>
  suggest(text, text.length, NAMES)?.picks.map(({ name }) => name) ?? [];

describe("what is offered while typing", () => {
  it.each<[string, string[]]>([
    ["Fix the gate #ho", ["Home", "Home repairs"]],
    ["Fix the gate #", ["Home", "Home repairs", "Séjour ski"]],
    // A name may hold spaces, and any of its words finds it, with or without accents
    ["#home r", ["Home repairs"]],
    ["#SKI", ["Séjour ski"]],
    ["#sejour", ["Séjour ski"]],
    ["Run @he", ["Health"]],
    ["Pay the plumber p1", ["Urgent"]],
    // Not shortcuts: inside a word, no longer at the caret, or nothing of that name
    ["me@he", []],
    ["Buy mp3", []],
    ["Pay p1 now", []],
    ["Pay p5", []],
    ["Ticket #4711", []],
    // Dates are Jess's to read
    ["Meet May on Sunday Street", []],
  ])("%s", (text, names) => {
    expect(offered(text)).toEqual(names);
  });
});

describe("a line as it is saved", () => {
  const repairs: Pick = { kind: "project", id: "repairs", name: "Home repairs" };
  const home: Pick = { kind: "project", id: "home", name: "Home" };
  const health: Pick = { kind: "label", id: "health", name: "Health" };
  const urgent: Pick = { kind: "priority", id: "urgent", name: "Urgent" };

  it("says what was picked beside it, wherever it stands", () => {
    expect(readLine("p1 Fix #Home repairs the gate @Health", [repairs, health, urgent])).toEqual({
      text: "Fix the gate",
      projectId: "repairs",
      labelIds: ["health"],
      priority: "urgent",
    });
  });

  it("keeps as typed what was never picked, or was changed since", () => {
    const text = "Meet May on Sunday Street #Homes p1";
    expect(readLine(text, [home])).toEqual({ text, projectId: null, labelIds: [], priority: null });
  });

  it("puts a pick in place of what was typed, with the caret after it", () => {
    const found = suggest("Fix #ho the gate", 7, NAMES);
    if (!found) throw new Error("Nothing was offered");
    expect(picked("Fix #ho the gate", found, repairs)).toEqual({
      text: "Fix #Home repairs the gate",
      caret: 18,
    });
  });
});
