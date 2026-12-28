// The address of a person's page: /people/<id>. It is opened from where they are named, such as a meeting's notes.

import { createRoute } from "@tanstack/react-router";

import { frameRoute } from "@/shell/frame-route";
import { PersonPage } from "./person";

export const personRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/people/$personId",
  component: function OnePerson() {
    return <PersonPage id={personRoute.useParams().personId} />;
  },
});
