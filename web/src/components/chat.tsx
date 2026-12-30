import type { ReactNode } from "react";

/** A chat message: yours, or another agent's, on sunken paper, Jess's as plain text. Jess's text arrives formatted from Markdown. */
export function Message({
  from,
  children,
}: {
  from: "you" | "agent" | "jess";
  children: ReactNode;
}) {
  return from !== "jess" ? (
    <div className="me" data-from={from}>
      {children}
    </div>
  ) : (
    <div className="grid gap-2" data-from="jess">
      {children}
    </div>
  );
}

/** Code Jess ran, and what it printed. */
export interface Ran {
  id: number;
  code: string;
  output: string | null;
}

/** What Jess did to get there, closed until opened. Tool output in the device's own monospace font. */
export function ShowWork({ steps, ran = [] }: { steps: string[]; ran?: Ran[] }) {
  return (
    <details className="work">
      <summary>Show work</summary>
      <p className="code muted mt-2">{steps.join(" · ")}</p>
      {ran.map(({ id, code, output }) => (
        <div key={id}>
          <pre className="code mt-2">{code}</pre>
          {output && <pre className="code muted mt-2">{output}</pre>}
        </div>
      ))}
    </details>
  );
}
