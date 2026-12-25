import type { ReactNode } from "react";

import type { IconName } from "@/components/actions";
import { Icon } from "@/components/icon";
import { Count } from "@/components/surfaces";
import { useAssistant } from "@/lib/theme";
import { drawn, rub, underline } from "@/pencil/draw";
import { useDrawn } from "@/pencil/use-marks";

/**
 * The android: the logo's two masks, filled with the accent and the ink. It never animates. A theme's own logo (D61)
 * takes its place, the same size, as a plain image: an SVG one is never inlined, so no script in it runs.
 */
export function Logo({ size, label }: { size?: number; label?: string }) {
  const { logo } = useAssistant();
  const style = size ? { width: `${String(size)}px`, height: `${String(size)}px` } : undefined;
  if (logo) return <img className="logo" style={style} src={logo} alt={label ?? ""} />;
  return label ? (
    <span className="logo" style={style} role="img" aria-label={label} />
  ) : (
    <span className="logo" style={style} aria-hidden="true" />
  );
}

export interface Tab {
  label: string;
  href: string;
  icon: IconName;
  /** How many wait in it: the inbox's count. */
  count?: number | undefined;
}

/** The tabs under the wordmark: the current one is underlined in pencil. */
export function Tabs({ tabs, current }: { tabs: Tab[]; current: string }) {
  const { ref } = useDrawn<HTMLElement, string>(current, (marks, nav) => {
    for (const tab of nav.querySelectorAll("a")) {
      const label = tab.querySelector("span");
      const on = tab.getAttribute("aria-current") === "page";
      if (!on) rub(marks, tab, drawn(tab, "under"));
      else if (label && !drawn(tab, "under").length)
        underline(marks, tab, label, { gap: -1, width: 3 });
    }
  });
  return (
    <nav className="tabs" ref={ref} aria-label="Screens">
      {tabs.map((tab) => (
        <a key={tab.href} href={tab.href} aria-current={tab.label === current ? "page" : undefined}>
          <span>{tab.label}</span>
          {tab.count ? <Count value={tab.count} label="waiting" /> : null}
        </a>
      ))}
    </nav>
  );
}

export interface HeaderProps {
  tabs: Tab[];
  current: string;
  /** Beside the wordmark: the Jess bar. */
  bar?: ReactNode | undefined;
  /** At its end, always in sight: what the month cost. */
  spend?: ReactNode | undefined;
  /** The id of the popover the android opens: Jess's menu. */
  menu?: string | undefined;
  onMenu?: (() => void) | undefined;
}

/** The desktop's header: the wordmark with the tabs under it, the android top right, looking at the content. */
export function Header({ tabs, current, bar, spend, menu, onMenu }: HeaderProps) {
  const { name } = useAssistant();
  return (
    <header className="header">
      <div className="rows">
        <div className="top">
          <span className="wordmark">{name}</span>
          {bar}
          {spend}
        </div>
        <Tabs tabs={tabs} current={current} />
      </div>
      <div className="pt-2 pr-6">
        <MenuButton size={72} menu={menu} onMenu={onMenu} />
      </div>
    </header>
  );
}

/** The android, which opens Jess's menu. */
export function MenuButton({
  size,
  menu,
  onMenu,
}: {
  size: number;
  menu?: string | undefined;
  onMenu?: (() => void) | undefined;
}) {
  const { name } = useAssistant();
  return (
    <button
      type="button"
      className="jess-menu"
      aria-label={`${name}'s menu`}
      popoverTarget={menu}
      onClick={onMenu}
    >
      <Logo size={size} />
    </button>
  );
}

/** The phone's tabs, at the bottom under the thumb. */
export function PhoneNav({ tabs, current }: { tabs: Tab[]; current: string }) {
  return (
    <nav className="phone-nav" aria-label="Screens">
      {tabs.map((tab) => (
        <a key={tab.href} href={tab.href} aria-current={tab.label === current ? "page" : undefined}>
          <Icon name={tab.icon} />
          {tab.label}
        </a>
      ))}
    </nav>
  );
}

/** An empty screen: the logo, simply there, and what it means. */
export function Empty({ title, line }: { title: string; line?: string | undefined }) {
  return (
    <div className="empty">
      <Logo size={190} />
      <h2>{title}</h2>
      {line && <p className="muted">{line}</p>}
    </div>
  );
}
