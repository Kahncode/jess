// Beside the cards of what Jess learned from your answers: the tasks a new label would go on (daily-1-items.js), and
// what your yes to doing something without asking means, with where to take it back (daily-1-permissions.js).

import { Link } from "@tanstack/react-router";

import { Line, Lines } from "@/components/surfaces";
import { Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf, type BesideOf, inARow } from "@/routes/inbox/time-words";
import { ALONE } from "@/routes/settings/alone-data";

function WouldGetIt({ beside }: { beside: BesideOf<"label"> }) {
  return (
    <Part title="What would get it">
      <Lines>
        {beside.items.map(({ item_id, title, where }) => (
          <Line
            key={item_id}
            main={
              <Link className="link" to="/projects/$itemId" params={{ itemId: item_id }}>
                {title}
              </Link>
            }
            end={<span className="small muted">{where}</span>}
          />
        ))}
      </Lines>
    </Part>
  );
}

function Allowing({ beside }: { beside: BesideOf<"allow"> }) {
  return (
    <Part title="What changes">
      <dl className="facts">
        <dt>Until now</dt>
        <dd>{inARow(beside.yeses)}</dd>
        <dt>From then on</dt>
        <dd>
          I {beside.does} in {beside.space}, and tell you after
        </dd>
        <dt>Still asks</dt>
        <dd>Anything that changes what is there already</dd>
        <dt>Take it back</dt>
        <dd>
          <Link className="link" to="/settings/$page" params={{ page: ALONE }}>
            Settings, What I can do alone
          </Link>
        </dd>
      </dl>
    </Part>
  );
}

/** Beside the card open, when it comes from what Jess learned. */
export function LearningAside({ card }: { card: Card }) {
  const label = besideOf(card, "label");
  const allow = besideOf(card, "allow");
  if (!label && !allow) return null;
  return (
    <aside className="inbox-aside">
      {label && <WouldGetIt beside={label} />}
      {allow && <Allowing beside={allow} />}
    </aside>
  );
}
