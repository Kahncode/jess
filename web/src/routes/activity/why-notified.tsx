// "Why did you ping me?" (features §22): what a notification told you of, each with why it came, as Jess worked it out
// then (jess/commands/notifications/words.py).

import { Link } from "@tanstack/react-router";

import type { Entry } from "@/routes/activity/data";

export function WhyNotified({ notified }: { notified: NonNullable<Entry["notified"]> }) {
  if (!notified.length) return null;
  return (
    <section className="sec" aria-label="Why I notified you">
      <h3>Why I notified you</h3>
      <dl className="facts one">
        {notified.map(({ id, title, why, decision_id }) => (
          <div key={id}>
            <dt>
              {decision_id ? (
                <Link className="link" to="/inbox" search={{ open: decision_id }}>
                  {title}
                </Link>
              ) : (
                title
              )}
            </dt>
            <dd>{why}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
