// What to look at in the week (plan-week.js): a calendar that can't be read, a block at the same time as an event, and
// days the copy of the calendars doesn't reach.

import { Button, LinkButton } from "@/components/button";
import { Dot } from "@/components/surfaces";
import { WHY } from "@/routes/settings/account-words";
import { useReconnect } from "@/routes/settings/use-reconnect";
import { useFormat } from "@/shell/format";
import type { Clash } from "./arrange";
import type { WeekState } from "./use-week";
import { DisplacedNotice } from "./plan/displaced";
import { OverNotices } from "./plan/over-notice";
import { readAt, type Unread, whenOf, nameOf } from "./words";

/** A calendar that can't be read, why, and Reconnect. */
export function UnreadNotice({
  unread,
  now,
  first,
}: {
  unread: Unread;
  now: Date;
  first: boolean;
}) {
  const format = useFormat();
  const { busy, said, reconnect } = useReconnect(unread);
  const { since, many } = unread;
  return (
    <div className="p-notice" role="status">
      <Dot status="failed" />
      <p className="grow">
        <b>{unread.title}</b> {WHY[unread.problem]}{" "}
        {since
          ? `${many ? "Their" : "Its"} events are as of ${readAt(format, since, now)}.`
          : `${many ? "Their" : "Its"} events aren't here yet.`}
        {first && " I've stopped planning until I can read it."}
        {said && ` ${said}`}
      </p>
      <span className="row">
        <Button
          action="connect"
          variant={first ? "primary" : undefined}
          disabled={busy}
          aria-label={`Reconnect. ${unread.title}`}
          onClick={() => void reconnect()}
        >
          Reconnect
        </Button>
      </span>
    </div>
  );
}

function ClashNotice({ clashes, onOpen }: { clashes: Clash[]; onOpen: (id: string) => void }) {
  const format = useFormat();
  return (
    <div className="p-notice" role="status">
      <Dot status="soon" />
      <div className="grid grow gap-2">
        {clashes.map(({ block, events }) => {
          const names = events.map((event) =>
            nameOf({ kind: "google", id: event.id, event, calendar: undefined }),
          );
          return (
            <p key={block.id}>
              <LinkButton
                onClick={() => {
                  onOpen(block.id);
                }}
              >
                {block.title}
              </LinkButton>{" "}
              is at the same time as {[...new Set(names)].join(" and ")}:{" "}
              {whenOf({ kind: "jess", id: block.id, block }, format)}.
            </p>
          );
        })}
      </div>
    </div>
  );
}

export function Notices({ week }: { week: WeekState }) {
  const { view, problem } = week.planned.planning;
  // One that is on the week shown, before or after
  const displaced = (view?.displaced ?? []).filter(({ blocks }) =>
    blocks.some(({ block_id: id }) =>
      week.entries.some((entry) => entry.id === id || entry.id === `ghost:${id}`),
    ),
  );
  return (
    <>
      {week.query.isError && !week.query.data && (
        <div className="p-notice" role="status">
          <Dot status="failed" />
          <p className="grow">I can&apos;t show this week just now.</p>
          <span className="row">
            <Button action="run" onClick={() => void week.query.refetch()}>
              Try again
            </Button>
          </span>
        </div>
      )}
      {week.unread.map((unread, n) => (
        <UnreadNotice
          key={`${unread.connection} ${unread.problem}`}
          unread={unread}
          now={week.now}
          first={n === 0}
        />
      ))}
      {problem && week.pane !== "nothing" && (
        <div className="p-notice" role="status">
          <Dot status="failed" />
          <p className="grow">{problem}</p>
        </div>
      )}
      <OverNotices week={week} />
      <DisplacedNotice displaced={displaced} onOpen={week.open} />
      {week.clashes.length > 0 && <ClashNotice clashes={week.clashes} onOpen={week.open} />}
      {week.outside && (
        <p className="muted">
          I keep your calendars from 30 days ago to a year ahead, so events may be missing here.
        </p>
      )}
    </>
  );
}
