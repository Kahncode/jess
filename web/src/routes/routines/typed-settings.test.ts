import { expect, it } from "vitest";

import { fieldsOf, settingsFrom, typedSettings } from "./typed-settings";

const SCHEMA = {
  $defs: { Tone: { type: "string", enum: ["warm", "plain"] } },
  type: "object",
  required: ["who", "map", "found"],
  properties: {
    who: { type: "string", title: "Who" },
    since_days: { anyOf: [{ type: "integer", minimum: 1 }, { type: "null" }], default: null },
    tone: { $ref: "#/$defs/Tone", default: "warm" },
    urgent: { type: "boolean", default: false },
    words: { type: "array", items: { type: "string" }, default: [] },
    map: { type: "object" },
    extra: { type: "object" },
    // What the parts before it found: Jess gives it
    found: { type: "array", items: { type: "object" } },
  },
};

it("reads the fields a script takes, and names those no form can hold", () => {
  const { fields, missing } = fieldsOf(SCHEMA);
  expect(fields.map(({ name, kind, required }) => [name, kind, required])).toEqual([
    ["who", "text", true],
    ["since_days", "integer", false],
    ["tone", "choice", false],
    ["urgent", "boolean", false],
    ["words", "list", false],
  ]);
  expect(fields[1]).toMatchObject({ label: "Since days", least: 1 });
  expect(missing).toEqual(["Map"]);
});

it("gives back what was typed, without what is left empty, and with what no field shows", () => {
  const { fields } = fieldsOf(SCHEMA);
  const was = { who: "Ana", since_days: 3, extra: { kept: true } };
  const typed = typedSettings(fields, was);
  expect(typed).toEqual({ who: "Ana", since_days: "3", tone: "warm", urgent: false, words: "" });
  expect(
    settingsFrom(fields, { ...typed, since_days: "", urgent: true, words: "red\n\n blue " }, was),
  ).toEqual({
    who: "Ana",
    tone: "warm",
    urgent: true,
    words: ["red", "blue"],
    extra: { kept: true },
  });
});
