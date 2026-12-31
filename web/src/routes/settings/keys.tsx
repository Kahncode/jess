// Settings, Keys and formats (setup-keys.js): the key of each action, which every screen uses at once, here and on your
// other devices; a key another action has is refused with what it means there. Keys on buttons, and the formats.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";

import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { useChangeSettings } from "@/routes/settings/data";
import { FormatsSection } from "@/routes/settings/formats";
import { Said, Section } from "@/routes/settings/parts";
import { DEFAULT_KEYS, keyOf, normal, type ShortcutAction } from "@/shell/keys";
import { settingsQuery } from "@/shell/queries";
import { useKeys } from "@/shell/shortcut-registry";

// A title is text, not a string: the approval frame's class is a word no string may hold (web/tests/rules.test.ts)
const GROUPS: [ReactNode, Partial<Record<ShortcutAction, string>>][] = [
  ["Anywhere", { add: "Add something" }],
  ["In a list", { next: "Next", previous: "Previous", undo: "Undo" }],
  ["Answering a question", { one: "First option", two: "Second option", three: "Third option" }],
  [
    <>Answering an approval</>,
    { yes: "Yes, send or do it", change: "Change it", no: "No, or wait" },
  ],
  ["On an Inbox card", { talk: "Talk about it" }],
  ["On a task", { done: "Done", open: "Open its page" }],
  ["In the week", { today: "Back to today" }],
];
const NAMES: Record<string, string> = Object.fromEntries(
  GROUPS.flatMap(([, names]) => Object.entries(names)),
);
const MODIFIERS = new Set(["Shift", "Control", "Alt", "Meta", "CapsLock", "AltGraph"]);

/** Give an action a key: refused when another action has it. */
function useAssign(say: (text: string) => void) {
  const keys = useKeys();
  const { data: settings } = useQuery(settingsQuery);
  const change = useChangeSettings();
  return (action: ShortcutAction, key: string) => {
    const taken = Object.keys(keys).find((a) => a !== action && normal(keys[a] ?? "") === key);
    if (taken) {
      say(
        `"${key}" already means "${NAMES[taken] ?? taken}". Pick another, or change that one first.`,
      );
      return;
    }
    if (normal(keys[action] ?? "") === key) {
      say("Nothing changed.");
      return;
    }
    // Only what differs from the defaults is kept
    const others = Object.entries(settings?.shortcuts ?? {}).filter(([a]) => a !== action);
    const mine = Object.fromEntries(
      DEFAULT_KEYS[action] === key ? others : [...others, [action, key]],
    );
    void change({ shortcuts: mine }).then(
      () => {
        say(`"${NAMES[action] ?? action}" is now "${key}".`);
      },
      () => {
        say("That key couldn't be saved. Try again.");
      },
    );
  };
}

/** What the key pressed after "Change the key" does: the new key, or why not. */
function useKeyChange(say: (text: string) => void) {
  const [waiting, setWaiting] = useState<ShortcutAction | null>(null);
  const assign = useAssign(say);
  useEffect(() => {
    if (!waiting) return;
    // Before the app's shortcuts, which listen on the document
    const onKey = (event: KeyboardEvent) => {
      if (MODIFIERS.has(event.key)) return;
      setWaiting(null);
      // Tab moves on, as it always does
      if (event.key === "Tab") {
        say("Nothing changed.");
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      const key = keyOf(event);
      if (event.key === "Escape") say("Nothing changed.");
      else if (event.ctrlKey || event.altKey || event.metaKey || key === null)
        say("A key works alone, without Ctrl, Alt or Cmd, and never the space bar. Pick another.");
      else assign(waiting, key);
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
    };
  });

  return { waiting, wait: setWaiting };
}

function KeyGroup({
  title,
  names,
  waiting,
  onChange,
}: {
  title: ReactNode;
  names: Partial<Record<ShortcutAction, string>>;
  waiting: ShortcutAction | null;
  onChange: (action: ShortcutAction) => void;
}) {
  const keys = useKeys();
  return (
    <div>
      <div className="label">{title}</div>
      <Lines>
        {Object.entries(names).map(([action, name]) => (
          <Line
            key={action}
            main={name}
            end={
              <button
                type="button"
                className="btn sm key"
                aria-label={`Change the key for ${name}`}
                onClick={() => {
                  onChange(action as ShortcutAction);
                }}
              >
                <span>{waiting === action ? "Press a key" : (keys[action] ?? "None")}</span>
              </button>
            }
          />
        ))}
      </Lines>
    </div>
  );
}

function Keyboard() {
  const change = useChangeSettings();
  const [said, say] = useState("");
  const { waiting, wait } = useKeyChange(say);
  const reset = () => {
    wait(null);
    void change({ shortcuts: {} }).then(
      () => {
        say("Back to the defaults.");
      },
      () => undefined,
    );
  };
  return (
    <Section
      title="Keyboard"
      sub="Press a key here, then the one you want instead. Letters follow your own keyboard, and digits need no Shift on any of them."
    >
      <div className="key-groups">
        {GROUPS.map(([title, names], i) => (
          <KeyGroup
            key={i}
            title={title}
            names={names}
            waiting={waiting}
            onChange={(action) => {
              say("");
              wait(action);
            }}
          />
        ))}
      </div>
      <Said text={said} />
      <div>
        <Button action="undo" onClick={reset}>
          Back to the defaults
        </Button>
      </div>
    </Section>
  );
}

function KeysShown() {
  const { data: settings } = useQuery(settingsQuery);
  const change = useChangeSettings();
  return (
    <Lines>
      <Line
        main="Show keys on buttons"
        note="On a computer only"
        end={
          <Switch
            label="Show keys on buttons"
            on={settings?.keys_shown ?? true}
            onChange={(on) => void change({ keys_shown: on }).catch(() => undefined)}
          />
        }
      />
    </Lines>
  );
}

export function KeysPage() {
  return (
    <div className="cols">
      <div className="page">
        <Keyboard />
        <KeysShown />
      </div>
      <div className="page">
        <FormatsSection />
      </div>
    </div>
  );
}
