// A day longer than your limit (plan-week.js, Overtime): how long, why, and the way back to the limit, which plans again.

import { Button } from "@/components/button";
import { useFormat } from "@/shell/format";
import type { WeekState } from "../use-week";
import { keepText, longText, reasonText } from "./over";

/** On a computer, each long day of the week shown; on a phone, the day shown. */
export function OverNotices({ week }: { week: WeekState }) {
  const format = useFormat();
  const { over, planning } = week.planned;
  const ofWeek = over.filter(({ day }) => week.week.includes(day) && day >= week.today);
  return ofWeek
    .filter(({ day }) => !week.phone || day === week.day)
    .map((long) => (
      <div key={long.day} className="p-notice" role="status">
        <p className="grow">
          <b>{longText(format, long)}</b> {reasonText(format, long, ofWeek.length === 1, week.now)}
        </p>
        <span className="row">
          <Button
            small
            disabled={planning.running || Boolean(week.stopped)}
            onClick={() => {
              planning.keepToLimit(long.day);
            }}
          >
            {keepText(long)}
          </Button>
        </span>
      </div>
    ));
}
