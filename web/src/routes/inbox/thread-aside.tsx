// Beside the card that offers to go through a thread of emails (daily-1-mail.js, A long thread): who is in it, since
// when, and how to have one gone through without being asked.

import { JESS_LABEL } from "@/lib/jess-calendar";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf, spokenDay } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

export function ThreadAside({ card }: { card: Card }) {
  const format = useFormat();
  const thread = besideOf(card, "thread");
  if (!thread) return null;
  return (
    <aside className="inbox-aside">
      <Part title="Who is in it">
        <Facts
          rows={[
            ["People", [...thread.people, "you"].join(", ")],
            ["From", `${format.shortDay(thread.first_at)} to ${spokenDay(format, thread.last_at)}`],
          ]}
        />
      </Part>
      <p className="small muted">
        Label any thread &quot;{JESS_LABEL}&quot; in Gmail and I go through it without asking.
      </p>
    </aside>
  );
}
