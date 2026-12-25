// Today's state: the day where you are, which becomes the next at midnight, the cards that need an answer today, and
// how much of it can be trusted: read from Jess, or the device's last copy.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";

import { deviceTimeZone } from "@/lib/format";
import { useUpdatingBackInS } from "@/lib/updating";
import { useInbox, useOnline } from "@/routes/inbox/data";
import { addDays } from "@/routes/week/data";
import { unreadOf } from "@/routes/week/words";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { arrangeDay, spareOf } from "./arrange";
import { otherDayQuery, todayQuery } from "./data";

/** At midnight, what others sort by today is read again: which cards need you today, and today's automations. */
function useNewDay(today: string) {
  const queryClient = useQueryClient();
  const was = useRef(today);
  useEffect(() => {
    if (was.current === today) return;
    was.current = today;
    void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    void queryClient.invalidateQueries({ queryKey: ["automations"] });
  }, [queryClient, today]);
}

/**
 * Back online: the day is read again at once. The cards wait for the live stream, as in the Inbox: read before the
 * answers given offline went, they would come back for a moment.
 */
function useBackOnline(online: boolean) {
  const queryClient = useQueryClient();
  const was = useRef(online);
  useEffect(() => {
    if (online && !was.current) void queryClient.invalidateQueries({ queryKey: ["day"] });
    was.current = online;
  }, [queryClient, online]);
}

export function useToday() {
  const format = useFormat();
  const now = useNow();
  const online = useOnline();
  const backInS = useUpdatingBackInS();
  const today = format.dayKey(now);
  const zone = format.timeZone ?? deviceTimeZone();
  useNewDay(today);
  useBackOnline(online);
  const query = useQuery(todayQuery(today, zone));
  const inbox = useInbox();
  const read = query.data;
  const cards = inbox.query.data;

  const rows = useMemo(() => (read ? arrangeDay(read.view, format) : []), [read, format]);
  const unread = useMemo(() => unreadOf(read?.view.calendars ?? []), [read]);
  const tasks = read?.view.tasks ?? [];
  const finished = tasks.length > 0 && tasks.every((task) => task.done);
  const saved = [read, cards].filter((each) => each && (!online || each.saved));
  // The oldest of what is shown
  const offlineSince = saved.flatMap((each) => each?.at ?? []).sort()[0] ?? null;
  const offline = !online || offlineSince !== null;
  const tomorrow = useQuery({
    ...otherDayQuery(addDays(today, 1), zone),
    enabled: finished && !offline,
  });
  return {
    now,
    today,
    zone,
    query,
    read,
    rows,
    unread,
    finished,
    /** Nothing can be ticked or added: Jess can't be reached, or is updating. */
    readOnly: offline || backInS !== null,
    offline,
    offlineSince,
    backInS: offline ? null : backInS,
    spare: read ? spareOf(read.view, now) : null,
    cards: inbox.cards,
    cardsRead: cards !== undefined,
    tomorrow: offline ? undefined : tomorrow.data?.view,
  };
}

export type TodayState = ReturnType<typeof useToday>;
