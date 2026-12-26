// The Inbox's place in the app: its address, and its tab, with how many cards wait (src/screens.ts);
// and the page of what Jess made of something you added.

import { createRoute } from "@tanstack/react-router";

import { Review } from "@/routes/added/review";
import { InboxScreen } from "@/routes/inbox/inbox";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const inboxRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/inbox",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Inbox() {
    return <InboxScreen open={inboxRoute.useSearch().open} />;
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
  more: [addedRoute],
} satisfies Screen;
