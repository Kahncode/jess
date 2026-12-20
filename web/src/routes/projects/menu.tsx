// A menu under a button (plan-item-1-more.js): its choices, a line between groups. Opens with the first choice in
// focus; the arrows move, Escape, a click outside or a choice closes it, and the focus goes back to its button.

import { type ReactNode, useEffect, useRef, useState } from "react";

import type { IconName } from "@/components/actions";
import { Icon } from "@/components/icon";

export interface Choice {
  key: string;
  label: string;
  icon?: IconName | undefined;
  /** For a choice among values: the one chosen. */
  checked?: boolean | undefined;
  onChoose: () => void;
}

export type Entry = Choice | "line";

function focusable(menu: HTMLElement | null): HTMLButtonElement[] {
  return [...(menu?.querySelectorAll("button") ?? [])];
}

function onArrows(event: React.KeyboardEvent<HTMLDivElement>, close: () => void) {
  const items = focusable(event.currentTarget);
  const at = items.indexOf(document.activeElement as HTMLButtonElement);
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (event.key === "Escape") {
    event.stopPropagation();
    close();
  } else if (step !== undefined) {
    event.preventDefault();
    items[(at + step + items.length) % items.length]?.focus();
  }
}

/** Focus on the first choice when it opens; a press outside the menu and its button closes it. */
function useOpened(onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });
  useEffect(() => {
    focusable(ref.current)[0]?.focus();
    const outside = (event: PointerEvent) => {
      const box = ref.current?.parentElement?.parentElement;
      if (box && !box.contains(event.target as Node)) close.current();
    };
    document.addEventListener("pointerdown", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
    };
  }, []);
  return ref;
}

function ChoiceButton({ choice, onClose }: { choice: Choice; onClose: () => void }) {
  return (
    <button
      type="button"
      role={choice.checked === undefined ? "menuitem" : "menuitemradio"}
      aria-checked={choice.checked}
      onClick={() => {
        onClose();
        choice.onChoose();
      }}
    >
      {choice.icon && <Icon name={choice.icon} />}
      {choice.label}
    </button>
  );
}

/** The open list of choices. */
export function Menu({
  label,
  entries,
  onClose,
}: {
  label: string;
  entries: Entry[];
  onClose: () => void;
}) {
  const ref = useOpened(onClose);
  return (
    <div className="p-morebox">
      <div
        ref={ref}
        className="p-menu"
        role="menu"
        aria-label={label}
        onKeyDown={(event) => {
          onArrows(event, onClose);
        }}
      >
        {entries.map((entry, i) =>
          entry === "line" ? (
            <hr key={`line-${String(i)}`} />
          ) : (
            <ChoiceButton key={entry.key} choice={entry} onClose={onClose} />
          ),
        )}
      </div>
    </div>
  );
}

export interface MenuButtonProps {
  /** The menu's name, and the button's when its content says less. */
  label: string;
  content: ReactNode;
  entries: Entry[];
  className?: string | undefined;
  /** The button's own name for assistive technology, when its content is only an icon. */
  ariaLabel?: string | undefined;
}

/** A button that opens a menu under it. */
export function MenuButton({ label, content, entries, className, ariaLabel }: MenuButtonProps) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  return (
    <span className="relative inline-grid">
      <button
        ref={button}
        type="button"
        className={className ?? "btn sm"}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => {
          setOpen(!open);
        }}
      >
        {content}
      </button>
      {open && (
        <Menu
          label={label}
          entries={entries}
          onClose={() => {
            setOpen(false);
            button.current?.focus();
          }}
        />
      )}
    </span>
  );
}
