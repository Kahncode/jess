// The shortcut registry: the user's keys (resolveKeys) and the actions screens register, read by ShortcutProvider's one
// listener. The newest registration of an action wins, so the screen in front takes a key from the one behind it.

import { createContext, useContext, useLayoutEffect, useRef } from "react";

import { actionOf, type ShortcutAction } from "@/shell/keys";

interface Handler {
  current: () => void;
}

export class Registry {
  private keys: Readonly<Record<string, string>> = {};
  private readonly handlers = new Map<string, Handler[]>();

  /** The user's keys: action → key. */
  setKeys(keys: Readonly<Record<string, string>>) {
    this.keys = keys;
  }

  add(action: string, handler: Handler): () => void {
    const list = this.handlers.get(action) ?? [];
    this.handlers.set(action, [...list, handler]);
    return () => {
      this.handlers.set(
        action,
        (this.handlers.get(action) ?? []).filter((h) => h !== handler),
      );
    };
  }

  press(event: KeyboardEvent) {
    const action = actionOf(event, this.keys);
    const handler = action === null ? undefined : this.handlers.get(action)?.at(-1);
    if (!handler) return;
    event.preventDefault();
    handler.current();
  }
}

export const ShortcutContext = createContext<Registry | null>(null);
// The user's keys, action → key, to show them on buttons
export const KeysContext = createContext<Readonly<Record<string, string>>>({});

/** Every action's key, the user's own and the defaults: action → key. */
export function useKeys(): Readonly<Record<string, string>> {
  return useContext(KeysContext);
}

/** The key of an action, as shown on its button: "1", "y". */
export function useShortcutKey(action: ShortcutAction): string | undefined {
  return useContext(KeysContext)[action];
}

/** Run `handler` on the action's key while the component is shown and `enabled`. */
export function useShortcut(action: ShortcutAction, handler: () => void, enabled = true) {
  const registry = useContext(ShortcutContext);
  const latest = useRef(handler);
  // On commit, not after paint: a key pressed as soon as the screen shows already finds its action
  useLayoutEffect(() => {
    latest.current = handler;
  });
  useLayoutEffect(() => {
    if (!enabled || !registry) return;
    return registry.add(action, latest);
  }, [action, enabled, registry]);
}
