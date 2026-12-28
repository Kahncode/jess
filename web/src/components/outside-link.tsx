import type { ReactNode } from "react";

/** A link that opens another site, only at an https address, so nothing in it can run. At any other, it is not shown. */
export function OutsideLink({
  href,
  label,
  plain,
  children,
}: {
  href: string | null | undefined;
  /** What it opens, for assistive technology, when its words alone don't say. */
  label?: string | undefined;
  /** Its words stay as text where it can't be a link. */
  plain?: boolean | undefined;
  children: ReactNode;
}) {
  if (!href || !/^https:\/\//i.test(href)) return plain ? children : null;
  return (
    <a className="link" href={href} target="_blank" rel="noopener noreferrer" aria-label={label}>
      {children}
    </a>
  );
}
