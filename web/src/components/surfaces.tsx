import type { ReactNode } from "react";

import { Icon } from "@/components/icon";

/** A status. Its color always comes with its word. */
export type Status = "idle" | "soon" | "failed" | "done" | "active";

/** A flat bordered surface. `floating` for what floats (a notification), `modal` for a dialog. */
export function Card({
  children,
  floating,
  label,
}: {
  children: ReactNode;
  floating?: boolean | undefined;
  /** Its name for assistive technology, when it is a region of its own. */
  label?: string | undefined;
}) {
  return (
    <section className={floating ? "card floating" : "card"} aria-label={label}>
      {children}
    </section>
  );
}

/**
 * Content from outside (an email, a page), on sunken paper with its source. Never in Jess's voice or styling, and never
 * inside an approval's frame except as the content being approved.
 */
export function Outside({ source, children }: { source: string; children: ReactNode }) {
  return (
    <figure className="card outside m-0">
      <figcaption className="small muted">{source}</figcaption>
      <blockquote className="m-0">{children}</blockquote>
    </figure>
  );
}

/** A status dot. Never alone: the word beside it says it. */
export function Dot({ status }: { status: Status }) {
  return <span className={status === "idle" ? "dot" : `dot ${status}`} aria-hidden="true" />;
}

/** A label, with a status when it has one. */
export function Chip({ children, status }: { children: ReactNode; status?: Status }) {
  return (
    <span className="chip" data-status={status}>
      {status && <Dot status={status} />}
      {children}
    </span>
  );
}

/** How many wait, beside a tab: amber, "look now". */
export function Count({ value, label }: { value: number; label: string }) {
  return (
    <span className="count" aria-label={`${String(value)} ${label}`}>
      {value}
    </span>
  );
}

export interface MeterProps {
  label: string;
  /** What is used and of how much, already formatted: "€11.40 of €30". */
  value: string;
  /** 0 to 1. */
  share: number;
  note?: string | undefined;
}

/** A budget meter: what is used of a limit. */
export function Meter({ label, value, share, note }: MeterProps) {
  const percent = Math.round(Math.min(1, Math.max(0, share)) * 100);
  return (
    <div className="budget grid gap-2">
      <div className="flex items-center gap-2">
        <span className="flex-1">{label}</span>
        <span className="num">{value}</span>
      </div>
      <div
        className="meter"
        role="meter"
        aria-label={label}
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuetext={value}
      >
        <i style={{ width: `${String(percent)}%` }} />
      </div>
      {note && <span className="small muted">{note}</span>}
    </div>
  );
}

/** Something to look at now, such as why signing in didn't work: amber, with its icon, read out when it appears. */
export function Warning({ children }: { children: ReactNode }) {
  return (
    <div className="warning" role="alert">
      <Icon name="warn" />
      <span>{children}</span>
    </div>
  );
}

/** A command to run on the server, as it is typed. */
export function Command({ children }: { children: string }) {
  return <pre className="command">{children}</pre>;
}

/** Rows one under the other, each with a line between. */
export function Lines({ children }: { children: ReactNode }) {
  return <div className="lines">{children}</div>;
}

export interface LineProps {
  /** What the row is, then a note under it. */
  main: ReactNode;
  note?: ReactNode | undefined;
  /** A control or a value at its end. */
  end?: ReactNode | undefined;
  /** On a phone, its end goes under it. */
  wrap?: boolean | undefined;
}

/** One row of `Lines`. */
export function Line({ main, note, end, wrap }: LineProps) {
  return (
    <div className={wrap ? "line wrap" : "line"}>
      <span>
        {main}
        {note && (
          <>
            <br />
            <span className="small muted">{note}</span>
          </>
        )}
      </span>
      <span className="flex items-center gap-2">{end}</span>
    </div>
  );
}
