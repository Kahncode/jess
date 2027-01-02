// What opens beside the week from a band across its days: a trip, with its page, or time off.

import { Link } from "@tanstack/react-router";

import { ActionIcon } from "@/components/icon";
import { listed } from "@/routes/projects/when/words";
import type { Entry } from "@/routes/week/arrange";
import { Facts, Head, PaneTitle } from "@/routes/week/pane-parts";
import { aheadOfHome, tripDays } from "./words";
import { useHomeFormat } from "./zones";

export function AwayDetails({ entry }: { entry: Extract<Entry, { kind: "away" }> }) {
  const home = useHomeFormat();
  const { away } = entry;
  return (
    <div className="p-main">
      <PaneTitle entry={entry} when={tripDays(home, away)} />
      <div>
        <Link className="btn" to="/trips/$tripId" params={{ tripId: away.id }}>
          <ActionIcon action="show" />
          Open the trip
        </Link>
      </div>
      <Facts
        facts={[
          ["Where you stay", away.base_address],
          ["Project", away.project],
        ]}
      />
      {aheadOfHome(away) && <p className="muted">{aheadOfHome(away)}</p>}
    </div>
  );
}

export function OffDetails({ entry }: { entry: Extract<Entry, { kind: "off" }> }) {
  return (
    <div className="p-main">
      <Head entry={entry} />
      <Facts facts={[["Off", listed(entry.off.spaces)]]} />
      <p className="muted">
        I plan nothing of it then, but for what you said is still fine. The dates are those in your
        calendar.
      </p>
    </div>
  );
}
