// Today (features §19b, daily-1-today.js), where the app opens: what must be decided today beside the day itself, and
// what is ready and under way. On a phone, one column: the questions, your day, then the rest. Offline, it is the last
// copy seen, and says from when.

import { useRouter } from "@tanstack/react-router";
import type { MouseEvent } from "react";

import { Empty } from "@/components/nav";
import { usePhone } from "@/lib/phone";
import { Band } from "@/routes/inbox/parts";
import { UnreadNotice } from "@/routes/week/notices";
import { useFormat } from "@/shell/format";
import { Answers, CanWait } from "./answers";
import { firstOf } from "./arrange";
import { Motion, Tomorrow } from "./parts";
import { type TodayState, useToday } from "./use-today";
import { type Head, headOf } from "./words";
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

function Top({ head, phone, quiet }: { head: Head; phone: boolean; quiet: boolean }) {
  const title = phone ? (head.phoneTitle ?? head.title) : head.title;
  const note = phone ? head.phoneNote : head.note;
  return (
    <div className={quiet ? "sr-only" : undefined}>
      <h1 tabIndex={-1}>{title}</h1>
      {note && <p className="muted">{note}</p>}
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

export function TodayScreen() {
  const state = useToday();
  const phone = usePhone();
  const follow = useFollow();
  const waits = useWaiting(state);
  const head = useHead(state, waits);
  const format = useFormat();
  const first = state.tomorrow && firstOf(state.tomorrow, format);
  const { today, now, offline, offlineSince, backInS, finished, unread, tomorrow } = state;
  const nothing = state.cardsRead && !state.cards.length && !offline && !phone;

  const answers = <Answers cards={waits.cards} />;
  const canWait = <CanWait cards={waits.later} />;
  const day = <YourDay key={today} state={state} />;
  const motion = !offline && <Motion today={today} />;
  return (
    <div className="today" onClick={follow}>
      <Band offlineSince={offlineSince} backInS={backInS} />
      <div className="today-body">
        <Top head={head} phone={phone} quiet={phone && finished && !waits.cards.length} />
        {!offline &&
          unread.map((each, n) => (
            <UnreadNotice
              key={`${each.connection} ${each.problem}`}
              unread={each}
              now={now}
              first={n === 0}
            />
          ))}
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
      </div>
    </div>
  );
}
