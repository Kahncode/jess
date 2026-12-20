// The shortcut registry: the user's keys (resolveKeys) and the actions screens register, read by ShortcutProvider's one
// listener. The newest registration of an action wins, so the screen in front takes a key from the one behind it.

import { createContext, useContext, useEffect, useRef } from "react";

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

/** Run `handler` on the action's key while the component is shown and `enabled`. */
export function useShortcut(action: ShortcutAction, handler: () => void, enabled = true) {
  const registry = useContext(ShortcutContext);
  const latest = useRef(handler);
  useEffect(() => {
    latest.current = handler;
  });
  useEffect(() => {
    if (!enabled || !registry) return;
    return registry.add(action, latest);
  }, [action, enabled, registry]);
}
