// Beside the card that proposes going out from your home (daily-1-items.js, "Sites refuse me"): what changes, the same for
// everyone.

import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";

const CHANGES: [string, string][] = [
  ["Goes through home", "My web searches and the pages I read"],
  ["Your computer is off", "I go out from the server, as now"],
  ["Your home network", "I see nothing of it"],
  ["If you say no", "I won't ask again. It stays in Tools and models"],
];

export function HomeRouteAside({ card }: { card: Card }) {
  if (!besideOf(card, "home_route")) return null;
  return (
    <aside className="inbox-aside">
      <Part title="What changes">
        <Facts rows={CHANGES} />
      </Part>
    </aside>
  );
}
