// Beside the cards of what Jess learned from your answers: the tasks a new label would go on (daily-1-items.js), and
// what your yes to doing something without asking means, with where to take it back (daily-1-permissions.js).

import { Link } from "@tanstack/react-router";

import { Line, Lines } from "@/components/surfaces";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf, type BesideOf, inARow, spokenDay } from "@/routes/inbox/time-words";
import { ALONE } from "@/routes/settings/alone-data";
import { useFormat } from "@/shell/format";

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

type Answers = NonNullable<BesideOf<"allow">["answers"]>;

/** What you said yes to last, for an offer to take a kind of work without asking. */
function LastAnswers({ answers }: { answers: Answers }) {
  const format = useFormat();
  return (
    <>
      <Part title="Your last answers">
        <Facts rows={answers.map(({ title, at }) => [title, `Yes, ${spokenDay(format, at)}`])} />
      </Part>
      <p className="small muted">
        You can take it back in{" "}
        <Link className="link" to="/settings/$page" params={{ page: ALONE }}>
          What I can do alone
        </Link>
        .
      </p>
    </>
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
      {allow && !allow.answers && <Allowing beside={allow} />}
      {allow?.answers && <LastAnswers answers={allow.answers} />}
    </aside>
  );
}
