// The Inbox's parts around its cards (daily-2-inbox.js): the band when Jess can't take answers now, the list in its
// groups, the note on a card whose answer came back, the phone's top bar and the keys under the pane.

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Dot, Warning } from "@/components/surfaces";
import type { RefusedBecause } from "@/shell/answers-send";
import { useFormat } from "@/shell/format";
import { useShortcutKey } from "@/shell/shortcut-registry";
import { GROUPS, isEnded, type Shown } from "@/routes/inbox/data";
import { titleOf } from "@/routes/inbox/mail-words";
import { rowIcon, rowNote } from "@/routes/inbox/row-words";
import { quiet, spokenWhen } from "@/routes/inbox/time-words";

/** Offline, or updating: what is shown, and that answers wait. */
export function Band({
  offlineSince,
  backInS,
}: {
  offlineSince: string | null;
  /** While updating: in how many seconds Jess expects to be back. */
  backInS: number | null;
}) {
  const format = useFormat();
  if (offlineSince !== null) {
    const today = format.day(offlineSince) === "Today";
    const from = today ? format.time(offlineSince) : spokenWhen(format, offlineSince);
    return (
      <div className="inbox-band small" role="status">
        <Icon name="history" />
        <span>
          You&apos;re offline. This is from {from}. Your answers go when you&apos;re back.
        </span>
      </div>
    );
  }
  if (backInS === null) return null;
  const minutes = Math.max(1, Math.ceil(backInS / 60));
  return (
    <div className="inbox-band small" role="status">
      <Icon name="install" />
      <span>
        I&apos;m updating. You can read everything. Your answers go in when I&apos;m back, in about{" "}
        {minutes} min.
      </span>
    </div>
  );
}

function Row({ shown, on, onOpen }: { shown: Shown; on: boolean; onOpen: () => void }) {
  const format = useFormat();
  const { card, group } = shown;
  const when = card.decide_by
    ? group === "today" && !(isEnded(card) && format.day(card.decide_by) !== "Today")
      ? format.time(card.decide_by)
      : format.day(card.decide_by)
    : "";
  const gist = rowNote(card, format);
  return (
    <button type="button" className="inbox-row" aria-current={on} onClick={onOpen}>
      <Icon name={rowIcon(shown)} />
      <span className="text">
        <span>{titleOf(card)}</span>
        {gist && <span className="small muted">{gist}</span>}
      </span>
      {group === "today" && when && !quiet(card) ? (
        <span className="small flex items-center gap-2">
          <Dot status="soon" />
          {when}
        </span>
      ) : (
        <span className="small muted num">{when}</span>
      )}
    </button>
  );
}

/** The cards in their groups: Today, This week, No rush. */
export function List({
  cards,
  open,
  onOpen,
}: {
  cards: Shown[];
  open: Shown | undefined;
  onOpen: (shown: Shown) => void;
}) {
  return GROUPS.map(({ id, label }) => {
    const inGroup = cards.filter((shown) => shown.group === id);
    if (!inGroup.length) return null;
    return (
      <div key={id}>
        <div className="label">{label}</div>
        {inGroup.map((shown) => (
          <Row
            key={shown.card.id}
            shown={shown}
            on={shown.card.id === open?.card.id}
            onOpen={() => {
              onOpen(shown);
            }}
          />
        ))}
      </div>
    );
  });
}

const REFUSED: Record<RefusedBecause, string> = {
  changed:
    "This changed before your answer reached me, so I didn't use it. Here it is as it is now.",
  expired: "This expired before your answer reached me, so I didn't use it.",
  answered: "This was answered somewhere else before your answer reached me.",
  dismissed: "This was dismissed before your answer reached me.",
  unread: "I can't read your calendars right now, so I changed nothing. Answer again in a while.",
  key: "That looks like a key, and I never read keys, so I didn't use your answer.",
  unfit: "Your answer no longer fits this, so I didn't use it.",
};

/** Why an answer given here came back. */
export function Refused({
  because,
  onClose,
}: {
  because: RefusedBecause;
  onClose?: (() => void) | undefined;
}) {
  return (
    <div className="grid justify-items-start gap-2">
      <Warning>{REFUSED[because]}</Warning>
      {onClose && (
        <Button action="close" small onClick={onClose}>
          Close
        </Button>
      )}
    </div>
  );
}

/** The phone's top bar: where you are, the steps, and the whole list. */
export function PhoneTop({
  at,
  total,
  showList,
  onStep,
  onToggle,
}: {
  at: number;
  total: number;
  showList: boolean;
  onStep: (by: number) => void;
  onToggle: () => void;
}) {
  const step = (by: number, name: string, icon: "left" | "right", off: boolean) => (
    <button
      type="button"
      className="btn sm"
      aria-label={name}
      disabled={off}
      onClick={() => {
        onStep(by);
      }}
    >
      <Icon name={icon} />
    </button>
  );
  return (
    <div className="inbox-top">
      <h1 className="grow">Inbox</h1>
      {total > 0 && (
        <>
          <span className="small muted num">
            {at + 1} of {total}
          </span>
          {step(-1, "Previous", "left", at <= 0)}
          {step(1, "Next", "right", at >= total - 1)}
          <button type="button" className="btn sm" aria-pressed={showList} onClick={onToggle}>
            <Icon name="list" />
            All
          </button>
        </>
      )}
    </div>
  );
}

/** The keys that move and undo, under the pane on a computer. */
export function Keys() {
  const keys = [useShortcutKey("next"), useShortcutKey("previous"), useShortcutKey("undo")];
  const [next, previous, undo] = keys;
  return (
    <p className="small muted inbox-keys">
      <kbd>{next}</kbd>
      <kbd>{previous}</kbd> move&ensp;<kbd>{undo}</kbd> undo
    </p>
  );
}
