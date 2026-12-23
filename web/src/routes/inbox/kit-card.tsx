// The card that stays until the current recovery kit is saved (daily-1-recovery.js; features §4b): the command to run
// on the server and its check code, with why beside it. It takes no other answer and can't be dismissed: Jess drops it
// once the code is right.

import { useId } from "react";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { Warning } from "@/components/surfaces";
import { type Card, isKit } from "@/routes/inbox/data";
import { KIT_COMMAND, useCodeForm } from "@/routes/settings/recovery-kit";

export function KitCard({ card }: { card: Card }) {
  const title = useId();
  const input = useId();
  const { submit, field, refused, busy } = useCodeForm();
  const line = "line" in card.payload ? card.payload.line : null;
  return (
    <section className="card decision" aria-labelledby={title}>
      <div>
        <h3 id={title}>{card.payload.title}</h3>
        {line && <p className="muted">{line}</p>}
      </div>
      <Command>{KIT_COMMAND}</Command>
      <p className="small muted">
        Run it on your server, keep the kit in your password manager, then type the code from its
        last line.
      </p>
      <form className="grid gap-1" onSubmit={submit}>
        <label className="label" htmlFor={input}>
          Check code
        </label>
        <div className="flex gap-2">
          <span className="field min-w-0 flex-1">
            <input id={input} {...field} />
          </span>
          <Button
            type="submit"
            variant="primary"
            action="confirm"
            aria-disabled={busy ? true : undefined}
          >
            Check the code
          </Button>
        </div>
      </form>
      {refused && <Warning>{refused}</Warning>}
    </section>
  );
}

/** Beside the card open, when it asks for the kit. */
export function KitAside({ card }: { card: Card }) {
  if (!isKit(card)) return null;
  return (
    <aside className="inbox-aside">
      <section className="sec">
        <h3>Why it matters</h3>
        <p>
          The kit holds the key to your vault. It only ever shows on your server, never in this app.
        </p>
      </section>
      <section className="sec">
        <h3>Until then</h3>
        <p className="muted">This stays here.</p>
      </section>
    </aside>
  );
}
