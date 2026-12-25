// The month's model spend, always in sight (features §21, shell.js): what is used of the limit. It opens Model and
// search costs. A plain link: the frame follows it within the app.

import { useQuery } from "@tanstack/react-query";

import { COSTS, meterQuery, shareOf } from "@/routes/costs/data";
import { useFormat } from "@/shell/format";

export function SpendMeter() {
  const format = useFormat();
  const { data: meter } = useQuery(meterQuery);
  if (!meter) return null;
  const reached = meter.level === "reached";
  const words = `Model and search costs this month: ${format.dollars(meter.used)} of ${format.dollars(meter.limit)}`;
  // Whole dollars are enough at a glance, and never round up to a limit not reached
  const used = reached ? meter.used : Math.floor(meter.used);
  return (
    <a
      className="spend num small"
      href={COSTS}
      data-level={meter.level}
      title={words}
      aria-label={reached ? `${words}. The limit is reached` : words}
    >
      <span>
        {format.dollars(used)} / {format.dollars(meter.limit)}
      </span>
      <span className="meter">
        <i style={{ width: `${String(shareOf(meter.used, meter.limit) * 100)}%` }} />
      </span>
    </a>
  );
}
