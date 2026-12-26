import { describe, expect, it } from "vitest";

import { actionOf, DEFAULT_KEYS, resolveKeys } from "@/shell/keys";

const press = (key: string, code: string, target?: HTMLElement) => {
  const event = new KeyboardEvent("keydown", { key, code, bubbles: true });
  (target ?? document.body).dispatchEvent(event);
  return event;
};

describe("shortcuts", () => {
  it.each([
    ["QWERTY: a letter by its keycap", "j", "KeyJ", "next"],
    ["QWERTY: a digit", "1", "Digit1", "one"],
    ["AZERTY: a letter by its keycap, wherever the key is", "z", "KeyW", "undo"],
    ["AZERTY: the digit row without Shift", "&", "Digit1", "one"],
    ["Russian: a letter by the key's place", "о", "KeyJ", "next"],
    ["Greek: a letter by the key's place", "ζ", "KeyZ", "undo"],
    ["a named key", "Enter", "Enter", "open"],
    ["a key no action has", "x", "KeyX", null],
  ])("%s", (_, key, code, action) => {
    expect(actionOf(press(key, code), DEFAULT_KEYS)).toBe(action);
  });

  it("never fires while typing, nor with a modifier", () => {
    const field = document.body.appendChild(document.createElement("input"));
    const typed = new KeyboardEvent("keydown", { key: "j", code: "KeyJ", bubbles: true });
    field.dispatchEvent(typed);
    const copy = new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true });
    expect([actionOf(typed, DEFAULT_KEYS), actionOf(copy, DEFAULT_KEYS)]).toEqual([null, null]);
    field.remove();
  });

  it("leaves Enter to the button or link in focus, which it presses, and other keys to shortcuts", () => {
    const button = document.body.appendChild(document.createElement("button"));
    expect([
      actionOf(press("Enter", "Enter", button), DEFAULT_KEYS),
      actionOf(press("j", "KeyJ", button), DEFAULT_KEYS),
    ]).toEqual([null, "next"]);
    button.remove();
  });

  it("keeps each key to one action when the user takes a default's key", () => {
    const keys = resolveKeys({ previous: "j" });
    expect([keys.previous, keys.next, keys.undo]).toEqual(["j", undefined, "z"]);
  });
});
