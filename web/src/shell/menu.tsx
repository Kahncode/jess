// Jess's menu, under the logo (shell.js): the screens of the menu, then Settings after a line. A popover (D51): it
// closes on Escape or a click outside, and after a choice.

import { Link } from "@tanstack/react-router";
import { Fragment, useRef } from "react";

import { Icon } from "@/components/icon";
import type { ScreenEntry } from "@/shell/registry";
import { useAssistant } from "@/lib/theme";

export const MENU_ID = "jess-menu";

export function JessMenu({ groups }: { groups: ScreenEntry[][] }) {
  const menu = useRef<HTMLElement>(null);
  const { name } = useAssistant();
  const close = () => {
    try {
      if (menu.current?.matches(":popover-open")) menu.current.hidePopover();
    } catch {
      // A browser without popovers
    }
  };
  return (
    <nav id={MENU_ID} ref={menu} popover="auto" className="menu" aria-label={`${name}'s menu`}>
      {groups.map((group, index) => (
        <Fragment key={group[0]?.to}>
          {index > 0 && <hr />}
          {group.map((entry) => (
            <Link key={entry.to} to={entry.to} onClick={close}>
              <Icon name={entry.icon} />
              {entry.label}
            </Link>
          ))}
        </Fragment>
      ))}
    </nav>
  );
}
