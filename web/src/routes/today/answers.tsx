// What must be decided today, answered in place (daily-1-today.js): the Inbox's own cards of today, so an answer here is
// the same as there. An approval opens in the Inbox, where all it does is shown. Everything else that waits is under
// Can wait. How to work with me answers the cards about its lines in the same way.

import { Icon } from "@/components/icon";
import { Dot } from "@/components/surfaces";
import { AnswerList } from "@/routes/inbox/answer-list";
import type { Shown } from "@/routes/inbox/data";
import { titleOf } from "@/routes/inbox/mail-words";
import { rowIcon, rowNote } from "@/routes/inbox/row-words";
import { useFormat } from "@/shell/format";
import { LinkRow, Section } from "./parts";

const SHOWN_WAITING = 3;
const inboxAt = (id: string) => `/inbox?open=${encodeURIComponent(id)}`;

function ApprovalLink({ shown }: { shown: Shown }) {
  const format = useFormat();
  const { card } = shown;
  const note = rowNote(card, format);
  const by = card.decide_by
    ? `Decide by ${format.when(card.decide_by)}`
    : card.expires_at && `Expires ${format.when(card.expires_at)}`;
  return (
    <a className="card today-ask" href={inboxAt(card.id)}>
      <span className="flex items-center gap-2">
        <Icon name={rowIcon(shown)} />
        <b className="grow">{titleOf(card)}</b>
        <Icon name="right" />
      </span>
      {note && <span className="muted">{note}</span>}
      {by && (
        <span className="small flex items-center gap-2">
          <Dot status="soon" />
          {by}
        </span>
      )}
    </a>
  );
}

/** An approval opens in the Inbox; what was refused since is shown here. */
const approvalLink = (shown: Shown) =>
  shown.card.payload.template === "approve" && !shown.closed ? (
    <ApprovalLink shown={shown} />
  ) : null;

/** `back`: the page a step an answer opens comes back to. */
export function Answers({
  cards,
  back = "/today",
}: {
  cards: readonly Shown[];
  back?: string | undefined;
}) {
  return <AnswerList cards={cards} back={back} instead={approvalLink} />;
}

/** The others, the first few by when they are needed, and how many more are in the Inbox. */
export function CanWait({ cards }: { cards: readonly Shown[] }) {
  const format = useFormat();
  if (!cards.length) return null;
  // One more is shown as itself, not as "1 more"
  const shown = cards.length <= SHOWN_WAITING + 1 ? cards : cards.slice(0, SHOWN_WAITING);
  const more = cards.slice(shown.length);
  return (
    <Section title="Can wait">
      {shown.map((each) => (
        <LinkRow
          key={each.card.id}
          href={inboxAt(each.card.id)}
          icon={rowIcon(each)}
          title={titleOf(each.card)}
          note={rowNote(each.card, format)}
          right={each.card.decide_by ? format.day(each.card.decide_by) : undefined}
        />
      ))}
      {more[0] && (
        <LinkRow
          href={inboxAt(more[0].card.id)}
          icon="inbox"
          title={`${String(more.length)} more in your inbox`}
        />
      )}
    </Section>
  );
}
