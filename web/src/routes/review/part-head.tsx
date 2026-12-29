// The title of a part of the weekly review: going on to it moves the focus there.

import type { ReactNode } from "react";

export function PartHead({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div>
      <h2 tabIndex={-1}>{title}</h2>
      {children && <p className="muted">{children}</p>}
    </div>
  );
}
