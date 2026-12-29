// The Inbox's place in the app: its address, and its tab, with how many cards wait (src/screens.ts);
// the page of what Jess made of something you added, and the weekly review, opened from its card.

import { createRoute, useLocation } from "@tanstack/react-router";

import { Review } from "@/routes/added/review";
import { InboxScreen } from "@/routes/inbox/inbox";
import { reviewRoute } from "@/routes/review/route";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const inboxRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/inbox",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Inbox() {
    const { open } = inboxRoute.useSearch();
    // By another notification, or the same one again: the Inbox starts again from its card
    const asked = useLocation({ select: ({ state }) => state.asked });
    return <InboxScreen key={open ? `${open} ${asked ?? ""}` : ""} open={open} />;
  },
});

// What came of something you added, opened from its line and from its questions
const addedRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/added/$captureId",
  component: function Added() {
    const { captureId } = addedRoute.useParams();
    return (
      <div className="narrow added-page">
        <Review key={captureId} id={captureId} />
      </div>
    );
  },
});

export const inboxScreen = {
  entry: { label: "Inbox", to: "/inbox", icon: "inbox", place: "tab", order: 20 },
  route: inboxRoute,
  more: [addedRoute, reviewRoute],
} satisfies Screen;
