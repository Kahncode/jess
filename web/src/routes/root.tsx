import { Outlet } from "@tanstack/react-router";

import { IconSprite } from "@/components/icon";

/** Every screen: the icons and the pencil's graphite, once, then the screen. */
export function AppRoot() {
  return (
    <>
      <IconSprite />
      <Outlet />
    </>
  );
}
