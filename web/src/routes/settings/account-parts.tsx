// What an account's pages share (setup-0-google.js): the page with its way back, a checked line.

import { type ReactNode, useId } from "react";

import { Icon } from "@/components/icon";
import { Dot, Line, type Status } from "@/components/surfaces";

/** One page about an account, in the place of Connections. */
export function AccountPage({
  title,
  sub,
  back,
  onBack,
  children,
}: {
  title: string;
  sub: string;
  /** Where the way back goes: "Connections". */
  back: string;
  onBack: () => void;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section className="page confirm" aria-labelledby={heading}>
      <button type="button" className="link back" onClick={onBack}>
        <Icon name="left" />
        {back}
      </button>
      <div>
        <h2 id={heading}>{title}</h2>
        <p className="muted">{sub}</p>
      </div>
      {children}
    </section>
  );
}

/** What was found, with its mark: what works, what doesn't, and a way to fix it at its end. */
export function Check({
  status = "done",
  text,
  note,
  end,
}: {
  status?: Status;
  text: string;
  note?: string | undefined;
  end?: ReactNode;
}) {
  return (
    <Line
      wrap={Boolean(end)}
      main={
        <span className="flex items-center gap-2">
          <Dot status={status} />
          <span>
            {text}
            {note && (
              <>
                <br />
                <span className="small muted">{note}</span>
              </>
            )}
          </span>
        </span>
      }
      end={end}
    />
  );
}
