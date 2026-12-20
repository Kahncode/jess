// What the settings pages share: a section with its title and line, and a line that says what just happened.

import type { ReactNode } from "react";

/** A titled part of a page (jess-0-kit.js, J.section). */
export function Section({
  title,
  sub,
  children,
}: {
  title: string;
  /** One line under the title. */
  sub?: string | undefined;
  children: ReactNode;
}) {
  return (
    <section className="sec" aria-label={title}>
      <div>
        <h2>{title}</h2>
        {sub && <p className="muted">{sub}</p>}
      </div>
      {children}
    </section>
  );
}

/** What just happened, or why not, read out when it changes. */
export function Said({ text }: { text: string }) {
  return (
    <p className="small" role="status">
      {text}
    </p>
  );
}
