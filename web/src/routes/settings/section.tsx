// A section of a settings page (jess.js, J.section): its title, the line about it under the title, then its content.

import type { ReactNode } from "react";

export function Section({
  title,
  about,
  children,
}: {
  title: ReactNode;
  about?: string | undefined;
  children: ReactNode;
}) {
  return (
    <section className="sec">
      <div>
        <h2>{title}</h2>
        {about && <p className="muted">{about}</p>}
      </div>
      {children}
    </section>
  );
}
