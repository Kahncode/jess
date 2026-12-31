// Keyboard shortcuts (tech §1.16, DESIGN.md "Keys work on every keyboard"): stored per user as action → key, unique
// across all actions. A letter is the one printed on the key (`event.key`); a digit is the key's place in the digit row
// (`event.code`), so it needs no Shift on AZERTY; on a layout with no Latin letters, a letter falls back to the key's
// place. Screens name actions, never keys.

/** The mockup's defaults (setup-keys.js); Settings, Keys and formats, changes them. */
export const DEFAULT_KEYS = {
  add: "q",
  next: "j",
  previous: "k",
  undo: "z",
  one: "1",
  two: "2",
  three: "3",
  yes: "y",
  change: "e",
  no: "n",
  talk: "c",
  done: "d",
  open: "Enter",
  today: "t",
} as const satisfies Record<string, string>;

export type ShortcutAction = keyof typeof DEFAULT_KEYS;

/**
 * Each action's key: the user's own, then the defaults whose key no action of the user's took. So no two actions share
 * a key, whatever the user changed.
 */
export function resolveKeys(user: Readonly<Record<string, string>>): Record<string, string> {
  const keys: Record<string, string> = { ...user };
  const taken = new Set(Object.values(user).map(normal));
  for (const [action, key] of Object.entries(DEFAULT_KEYS)) {
    if (action in keys || taken.has(normal(key))) continue;
    keys[action] = key;
    taken.add(normal(key));
  }
  return keys;
}

/** A key as shortcuts compare it: a letter whatever its case. */
export function normal(key: string): string {
  return key.length === 1 ? key.toLowerCase() : key;
}

const LATIN = /^[a-z]$/;

/** The key a press means, as shortcuts store it ("j", "1", "Enter", "/"), or null for the space bar. */
export function keyOf(event: Pick<KeyboardEvent, "key" | "code">): string | null {
  const digit = /^(?:Digit|Numpad)(\d)$/.exec(event.code);
  if (digit) return digit[1] ?? null;
  const key = event.key.toLowerCase();
  if (LATIN.test(key)) return key;
  // A letter of another script: the key's place
  const place = /^Key([A-Z])$/.exec(event.code);
  if (place && /^\p{L}$/u.test(event.key)) return (place[1] ?? "").toLowerCase();
  return event.key === " " ? null : event.key;
}

/** Whether a press goes to a field: then it is typing, never a shortcut. A tick takes the space bar alone. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target.matches("input[type='checkbox']")) return false;
  return target.closest("input, textarea, select, [contenteditable='true']") !== null;
}

/** Whether Enter goes to the control in focus, which it presses, rather than to a shortcut. */
function pressesControl(key: string, target: EventTarget | null): boolean {
  return (
    key === "Enter" &&
    target instanceof HTMLElement &&
    target.closest("button, a[href], summary, [role='button'], [role='menuitem']") !== null
  );
}

/**
 * The action a press means, if any: never while typing, nor with Ctrl, Alt or Cmd held, nor Enter on a button or link,
 * which presses it.
 */
export function actionOf(
  event: KeyboardEvent,
  keys: Readonly<Record<string, string>>,
): string | null {
  if (event.ctrlKey || event.altKey || event.metaKey || isTyping(event.target)) return null;
  const key = keyOf(event);
  if (key === null || pressesControl(key, event.target)) return null;
  return Object.keys(keys).find((action) => normal(keys[action] ?? "") === key) ?? null;
}
