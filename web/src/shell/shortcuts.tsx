// The keyboard's one listener for the whole app, with the user's keys: screens register actions (useShortcut).

import { type ReactNode, useEffect, useState } from "react";

import { KeysContext, Registry, ShortcutContext } from "@/shell/shortcut-registry";

/** Listens to the keyboard for the whole app, with these keys: action → key. */
export function ShortcutProvider({
  keys,
  children,
}: {
  keys: Readonly<Record<string, string>>;
  children: ReactNode;
}) {
  const [registry] = useState(() => new Registry());
  useEffect(() => {
    registry.setKeys(keys);
  }, [registry, keys]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      registry.press(event);
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  }, [registry]);
  return (
    <ShortcutContext value={registry}>
      <KeysContext value={keys}>{children}</KeysContext>
    </ShortcutContext>
  );
}
