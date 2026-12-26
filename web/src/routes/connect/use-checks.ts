// The test calls after a sign-in (tech §5.1, §5.6): the calendars, the Jess calendar found or made, an event written there
// and removed, travel time and contacts. What each found becomes the guide's own words.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send, type Schemas } from "@/api/client";
import type { GoogleCheck, GoogleProblem } from "@/guides/google";
import { connectionsQuery, connectRefusal } from "@/routes/connect/data";

type Answer = Schemas["YourAnswer"];
type ProblemView = Schemas["ProblemView"];
/** `unknown`: nothing you did, such as no answer: testing again is all there is to do. */
export type CheckFound = GoogleProblem | "unknown" | null;

export interface Checked {
  /** Those tried: what stops them all is said once. */
  found: Partial<Record<GoogleCheck, CheckFound>>;
  jessCalendar: Schemas["JessCalendarSetup"] | null;
}

// Mail is off until you turn it on, so this guide never asks for its permissions
const LEFT_OUT: Partial<Record<Schemas["Permission"], GoogleProblem>> = {
  calendars_list: "calendars_left_out",
  events_read: "calendars_left_out",
  jess_calendar: "jess_calendar_left_out",
  own_events_write: "travel_left_out",
  contacts_read: "contacts_left_out",
};

export function problemOf(view: ProblemView | null | undefined): CheckFound {
  if (!view) return null;
  switch (view.problem) {
    case "api_switched_off":
      return view.api === "contacts" ? "contacts_off" : "calendars_off";
    case "permission_missing":
      return (view.permission && LEFT_OUT[view.permission]) ?? "unknown";
    case "client_refused":
      return "app_refused";
    case "not_signed_in":
    case "sign_in_ended":
      return "sign_in_ended";
    case "refused_by_organization":
      return "organization";
    default:
      return "unknown";
  }
}

const writeFound = (check: Schemas["WriteCheck"]): CheckFound =>
  check.state === "failed" ? (problemOf(check.problem) ?? "unknown") : null;

async function runChecks(id: string, answer: Answer): Promise<Checked> {
  const at = { params: { path: { connection_id: id } } };
  const { value } = await send((init) =>
    api.POST("/api/connections/{connection_id}/test", { ...at, ...init }),
  );
  const calendars = problemOf(value.problem);
  const contacts = problemOf(value.contacts);
  // Nothing more can work, and contacts fail for the same reason unless it is their own
  if (calendars) {
    const own = contacts !== calendars && { contacts };
    return { found: { calendars, ...own }, jessCalendar: null };
  }
  const { value: setup } = await send((init) =>
    api.POST("/api/connections/{connection_id}/jess-calendar", { ...at, body: answer, ...init }),
  );
  const { value: writes } = await send((init) =>
    api.POST("/api/connections/{connection_id}/test-writes", { ...at, ...init }),
  );
  const travel = writeFound(writes.travel);
  if (setup.state === "ask") return { found: { calendars, travel, contacts }, jessCalendar: setup };
  const jessCalendar =
    setup.state === "problem" ? problemOf(setup.problem) : writeFound(writes.jess_calendar);
  return { found: { calendars, jessCalendar, travel, contacts }, jessCalendar: setup };
}

/** The checks of one account, run when it is shown, and again when asked. */
export function useChecks(id: string) {
  const queryClient = useQueryClient();
  const [answer, setAnswer] = useState<Answer>({ make_new: false });
  const query = useQuery({
    queryKey: ["connection-test", id, answer],
    queryFn: async () => {
      try {
        return await runChecks(id, answer);
      } finally {
        void queryClient.invalidateQueries({ queryKey: connectionsQuery.queryKey });
      }
    },
    // Its calls write: only when asked
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  return {
    checked: query.data,
    busy: query.isFetching,
    refused: query.isError ? connectRefusal(query.error) : "",
    again: () => void query.refetch(),
    /** Which calendar is Jess's, as you say. */
    say: setAnswer,
  };
}
