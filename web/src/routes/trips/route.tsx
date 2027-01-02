// A trip's address, /trips/<id>: it has no tab, as the Week and its project open it.

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import { TripScreen } from "./page";

export const tripRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/trips/$tripId",
  component: function Trip() {
    const { tripId } = tripRoute.useParams();
    return <TripScreen key={tripId} id={tripId} />;
  },
});
