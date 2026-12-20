import sprite from "@/components/icons.svg?raw";
import { ACTION_ICONS, type Action, type IconName } from "@/components/actions";

// The symbols and the pencil's graphite filter, once per page. icons.svg is also what mockups.html uses
// (scripts/design_system.py). Its outer <svg> has a style attribute, which the page's content security policy refuses,
// so only what is inside it is taken.
const DEFS = /<defs>([\s\S]*)<\/defs>/.exec(sprite)?.[1] ?? "";

export function IconSprite() {
  return (
    <svg
      width="0"
      height="0"
      aria-hidden="true"
      className="absolute"
      dangerouslySetInnerHTML={{ __html: `<defs>${DEFS}</defs>` }}
    />
  );
}

/** An icon, hidden from assistive technology: the text beside it says what it means. */
export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" aria-hidden="true">
      <use href={`#${name}`} />
    </svg>
  );
}

/** The icon of an action. */
export function ActionIcon({ action }: { action: Action }) {
  return <Icon name={ACTION_ICONS[action]} />;
}
