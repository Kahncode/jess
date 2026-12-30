// What I found, as facts, and what to look at first (setup-connect-app.js, What I found and Found, with a warning): the
// same on its page in Settings and on its card in a chat.

import { Icon } from "@/components/icon";
import { OutsideLink } from "@/components/outside-link";
import { bare, type Found } from "@/routes/settings/found-data";
import { type Fact, howFacts, looksOf, runByFact, whatFacts } from "@/routes/settings/found-words";
import { useFormat } from "@/shell/format";

function Rows({ facts }: { facts: Fact[] }) {
  return facts.map(([term, value]) => (
    <div className="contents" key={term}>
      <dt>{term}</dt>
      <dd>{value}</dd>
    </div>
  ));
}

/** `more`: what else its card says. `brief`: whose it is and how it runs are said elsewhere. */
export function FoundFacts({
  found,
  brief = false,
  more = [],
}: {
  found: Found;
  brief?: boolean;
  more?: Fact[];
}) {
  const format = useFormat();
  return (
    <dl className="facts">
      <Rows facts={whatFacts(found)} />
      <dt>Found on</dt>
      <dd>
        {found.page ? (
          <OutsideLink href={found.page} plain>
            {bare(found.page)}
          </OutsideLink>
        ) : (
          "You gave it to me"
        )}
      </dd>
      {!brief && <Rows facts={[...runByFact(format, found), ...howFacts(found)]} />}
      <Rows facts={more} />
    </dl>
  );
}

/** Each with the warning's icon, and none in the pencil. */
export function LookFirst({ found }: { found: Found }) {
  const format = useFormat();
  return looksOf(format, found).map(({ title, text }) => (
    <section className="card" key={title} aria-label={title}>
      <div className="flex items-start gap-2">
        <Icon name="warn" />
        <div>
          <h3>{title}</h3>
          <p className="muted">{text}</p>
        </div>
      </div>
    </section>
  ));
}
