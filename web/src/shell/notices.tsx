// A notification with the app in front (features §22, daily-6-notification.js): shown here instead of on every device,
// over the screen, until it is opened or closed, or its card is answered. Several are one.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useEffect, useState } from "react";

import { Notification } from "@/components/notification";
import type { Told } from "@/lib/told";
import { GROUPS, inboxQuery } from "@/routes/inbox/data";
import { useLess } from "@/shell/less";
import { openTold } from "@/shell/told-opened";

const INBOX = "/inbox";
const NAMED = 3;
// As many as "Less of this" is said of at once (jess/commands/notifications/less.py)
const MOST_LESS = 20;

/** Several as one: it names the first of them, and opens the Inbox. */
function together(notices: readonly Told[]): Told | null {
  const [first, ...others] = notices;
  if (!first || !others.length) return first ?? null;
  // One that came as several names them itself, not always all of them: how many there are is then not said
  const several = ({ opens }: Told) => opens === INBOX;
  const names = notices.flatMap((told) => (several(told) ? told.body.split("\n") : [told.title]));
  const counted = !notices.some(several);
  const more = counted ? names.length - NAMED : 0;
  return {
    id: first.id,
    title: counted ? `${String(names.length)} things for you` : "Several things for you",
    body: [...names.slice(0, NAMED), ...(more > 0 ? [`And ${String(more)} more`] : [])].join("\n"),
    opens: INBOX,
    less: notices.flatMap(({ less }) => less).slice(0, MOST_LESS),
  };
}

const cardOf = (told: Told) =>
  new URL(told.opens, window.location.origin).searchParams.get("open") ?? "";

/** Those whose card was in the Inbox since they came, and no longer is: there is nothing left to open. */
function useSettled(notices: readonly Told[]): Told[] {
  const { data } = useQuery({ ...inboxQuery, enabled: false });
  const [seen, setSeen] = useState<ReadonlySet<string>>(new Set());
  const cards = new Set(data ? GROUPS.flatMap(({ id }) => data.inbox[id].map((c) => c.id)) : []);
  const there = notices.map(cardOf).filter((id) => cards.has(id) && !seen.has(id));
  if (there.length) setSeen(new Set([...seen, ...there]));
  return notices.filter((told) => seen.has(cardOf(told)) && !cards.has(cardOf(told)));
}

export function NoticeDock({
  notices,
  close,
}: {
  notices: readonly Told[];
  close: (closed: readonly Told[]) => void;
}) {
  const router = useRouter();
  const less = useLess();
  const settled = useSettled(notices);
  useEffect(() => {
    if (settled.length) close(settled);
  });
  const shown = together(notices.filter((told) => !settled.includes(told)));
  return (
    // Always there, so what comes in it is read out
    <div className="notice-dock" aria-live="polite">
      {shown && (
        <Notification
          title={shown.title}
          line={shown.body}
          onOpen={() => {
            close(notices);
            openTold(router, shown.opens);
          }}
          onLess={
            shown.less.length
              ? () => {
                  void less(shown.less).then((taken) => {
                    if (taken) close(notices);
                  });
                }
              : undefined
          }
          onClose={() => {
            close(notices);
          }}
        />
      )}
    </div>
  );
}
