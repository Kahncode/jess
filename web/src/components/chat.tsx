import type { ReactNode } from "react";

/** A chat message: yours on sunken paper, Jess's as plain text. Jess's text arrives formatted from Markdown. */
export function Message({ from, children }: { from: "you" | "jess"; children: ReactNode }) {
  return from === "you" ? (
    <div className="me" data-from="you">
      {children}
    </div>
  ) : (
    <div className="grid gap-2" data-from="jess">
      {children}
    </div>
  );
}

/** What Jess did to get there, closed until opened. Tool output in the device's own monospace font. */
export function ShowWork({ steps }: { steps: string[] }) {
  return (
    <details className="work">
      <summary>Show work</summary>
      <p className="code muted mt-2">{steps.join(" · ")}</p>
    </details>
  );
}
