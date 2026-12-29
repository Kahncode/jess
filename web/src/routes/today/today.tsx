// Today (features §19b, daily-1-today.js), where the app opens: what must be decided today beside the day itself, and
// what is ready and under way. On a phone, one column: the questions, your day, then the rest. The morning brief is over
// it until you close it, and the evening wrap takes its place. Offline, it is the last copy seen, and says from when.

import { useRouter } from "@tanstack/react-router";
import { type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";

import { Empty } from "@/components/nav";
import { usePhone } from "@/lib/phone";
import { Band } from "@/routes/inbox/parts";
import { UnreadNotice } from "@/routes/week/notices";
import { useFormat } from "@/shell/format";
import { Answers, CanWait } from "./answers";
import { firstOf } from "./arrange";
import { Brief } from "./brief";
import { Motion, Tomorrow } from "./parts";
import { useBrief, useWrap } from "./use-brief";
import { type TodayState, useToday } from "./use-today";
import { type Head, headOf } from "./words";
import { Wrap } from "./wrap";
import { YourDay } from "./your-day";

/** The screen's own links: the router follows them without loading the page again. */
function useFollow() {
  const router = useRouter();
  return (event: MouseEvent) => {
    const href = (event.target as Element).closest("a")?.getAttribute("href");
    if (!href?.startsWith("/") || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    void router.navigate({ href });
  };
}

interface TopProps {
  head: Head;
  phone: boolean;
  quiet: boolean;
  /** The brief, closed: what opens it again. */
  brief: ReactNode;
}

function Top({ head, phone, quiet, brief }: TopProps) {
  const title = phone ? (head.phoneTitle ?? head.title) : head.title;
  const note = phone ? head.phoneNote : head.note;
  return (
    <div className="today-head">
      <div className={quiet ? "sr-only" : undefined}>
        <h1 tabIndex={-1}>{title}</h1>
        {note && <p className="muted">{note}</p>}
      </div>
      {brief}
    </div>
  );
}

/** What waits, in its two parts: a card back only to say why its answer was refused is no answer to give. */
function useWaiting(state: TodayState) {
  const cards = state.cards.filter((shown) => shown.group === "today");
  const later = state.cards.filter((shown) => shown.group !== "today");
  const waiting = cards.filter((shown) => !shown.closed);
  return { cards, later, waiting };
}

function useHead(state: TodayState, { later, waiting }: ReturnType<typeof useWaiting>): Head {
  const { today, now, rows, spare, finished, unread, read, offline } = state;
  return headOf(useFormat(), {
    today,
    now,
    waiting: offline ? [] : waiting,
    later: later.length > 0,
    // An old copy says nothing of how the day stands
    rows: read && !offline ? rows : null,
    spare,
    finished,
    unread: unread.length > 0,
  });
}

/** The brief over the day, or the link that opens it again. Its Close and its link hand each other the focus. */
function useBriefOver(state: TodayState) {
  const brief = useBrief(state);
  const [turned, setTurned] = useState(false);
  const link = useRef<HTMLButtonElement>(null);
  const isOpen = brief?.isOpen ?? false;
  useEffect(() => {
    if (turned && !isOpen) link.current?.focus();
  }, [turned, isOpen]);
  if (!brief) return { over: null, link: null };
  const turn = (how: () => void) => () => {
    setTurned(true);
    how();
  };
  if (isOpen)
    return {
      over: (
        <Brief
          brief={brief}
          opened={turned}
          onClose={turn(brief.close)}
          cards={state.cards}
          readOnly={state.readOnly}
        />
      ),
      link: null,
    };
  return {
    over: null,
    link: (
      <button type="button" className="link small" ref={link} onClick={turn(brief.open)}>
        {brief.opens}
      </button>
    ),
  };
}

function Day({ state }: { state: TodayState }) {
  const phone = usePhone();
  const waits = useWaiting(state);
  const head = useHead(state, waits);
  const format = useFormat();
  const brief = useBriefOver(state);
  const first = state.tomorrow && firstOf(state.tomorrow, format);
  const { today, now, offline, finished, unread, tomorrow } = state;
  const nothing = state.cardsRead && !state.cards.length && !offline && !phone;

  const answers = <Answers cards={waits.cards} />;
  const canWait = <CanWait cards={waits.later} />;
  const day = <YourDay key={today} state={state} />;
  const motion = !offline && <Motion today={today} />;
  return (
    <>
      <Top
        head={head}
        phone={phone}
        quiet={phone && finished && !waits.cards.length}
        brief={brief.link}
      />
      {!offline &&
        unread.map((each, n) => (
          <UnreadNotice
            key={`${each.connection} ${each.problem}`}
            unread={each}
            now={now}
            first={n === 0}
          />
        ))}
      {brief.over}
      {phone ? (
        <>
          {answers}
          {day}
          {canWait}
          {motion}
        </>
      ) : (
        <div className="today-three">
          <div className="today-stack">
            {answers}
            {canWait}
            {nothing && <Empty title="Nothing needs you." line={first} />}
          </div>
          {day}
          <div className="today-stack">
            {motion}
            {finished && tomorrow && <Tomorrow view={tomorrow} />}
          </div>
        </div>
      )}
    </>
  );
}

export function TodayScreen() {
  const state = useToday();
  const follow = useFollow();
  const wrap = useWrap(state);
  return (
    <div className="today" onClick={follow}>
      <Band offlineSince={state.offlineSince} backInS={state.backInS} />
      <div className="today-body">
        {wrap ? <Wrap key={wrap.run_id} run={wrap} state={state} /> : <Day state={state} />}
      </div>
    </div>
  );
}
