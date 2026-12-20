import type { ComponentProps } from "react";

import type { Action } from "@/components/actions";
import { ActionIcon } from "@/components/icon";

export interface ButtonProps extends Omit<ComponentProps<"button">, "className"> {
  /** What it does, which gives its icon. Left out on a button that shows a value ("07:00"): it has none. */
  action?: Action | undefined;
  /** `primary`: one per screen. `delete`: outlined. `final`: filled, only to confirm what can't be undone. */
  variant?: "primary" | "delete" | "final" | undefined;
  small?: boolean | undefined;
  /** Its icon alone, in a square: give it an `aria-label`, the verb a label would say. */
  square?: boolean | undefined;
}

/** A button: its icon, then its label, a verb. */
export function Button({
  action,
  variant,
  small,
  square,
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  const className = ["btn", variant, small ? "sm" : undefined, square ? "square" : undefined]
    .filter(Boolean)
    .join(" ");
  return (
    <button type={type} className={className} {...rest}>
      {action && <ActionIcon action={action} />}
      {children}
    </button>
  );
}

/** A quiet action in a line of text, such as Back: a button that reads as a link. */
export function LinkButton({
  children,
  type = "button",
  ...rest
}: Omit<ComponentProps<"button">, "className">) {
  return (
    <button type={type} className="link" {...rest}>
      {children}
    </button>
  );
}
