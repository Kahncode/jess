// The test calls after a sign-in (tech §5.1, §5.6): the calendars, the Jess calendar found or made, an event written there
// and removed, travel time, the mail, Drive and contacts. What each found becomes the guide's own words.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send, type Schemas } from "@/api/client";
import type { GoogleCheck, GoogleProblem } from "@/guides/google-test";
import { connectionsQuery, connectRefusal } from "@/routes/connect/data";
import { driveQuery } from "@/routes/connect/drive-data";

type Answer = Schemas["YourAnswer"];
type ProblemView = Schemas["ProblemView"];
type Tried = Schemas["TriedConnection"];
/** `unknown`: nothing you did, such as no answer: testing again is all there is to do. */
export type CheckFound = GoogleProblem | "folder_lost" | "unknown" | null;

export interface Checked {
  /** Those tried: what stops them all is said once. */
  found: Partial<Record<GoogleCheck, CheckFound>>;
  jessCalendar: Schemas["JessCalendarSetup"] | null;
  /** Whether the sign-in could send mail, as tried, and whether Google was told it may. Null with mail left out. */
  sending: { could: Schemas["CanSend"]; chosen: boolean; granted: boolean } | null;
}

const LEFT_OUT: Record<Schemas["Permission"], GoogleProblem> = {
  calendars_list: "calendars_left_out",
  events_read: "calendars_left_out",
  jess_calendar: "jess_calendar_left_out",
  own_events_write: "travel_left_out",
  contacts_read: "contacts_left_out",
  drive_files: "files_left_out",
  drive_meet: "meet_notes_left_out",
  drive_read: "reading_files_left_out",
  drive_write: "filing_files_left_out",
  mail_read: "mail_left_out",
  mail_drafts: "drafts_left_out",
  mail_labels: "labels_left_out",
  mail_send: "sending_left_out",
  mail_organize: "organizing_left_out",
  mail_auto_reply: "auto_reply_left_out",
};

const OFF: Record<Schemas["Api"], GoogleProblem> = {
  calendars: "calendars_off",
  contacts: "contacts_off",
  mail: "mail_off",
  files: "files_off",
};

export function problemOf(view: ProblemView | null | undefined): CheckFound {
  if (!view) return null;
  switch (view.problem) {
    case "api_switched_off":
      return OFF[view.api ?? "calendars"];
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

/** The mail's part: every permission left out is said, not only the first the test met. */
function mailFound({ mail, connection }: Tried): Checked["found"] {
  if (!mail) return {};
  const { choice } = connection.mail;
  const left = new Set(connection.missing);
  if (mail.problem?.permission) left.add(mail.problem.permission);
  const missing = mail.problem?.problem === "permission_missing";
  const problem = missing ? null : problemOf(mail.problem);
  // Without an answer from Gmail, only what is missing is known
  const asked = (permission: Schemas["Permission"], check: GoogleCheck) => {
    if (left.has(permission)) return { [check]: LEFT_OUT[permission] };
    return problem ? {} : { [check]: null };
  };
  return {
    mail: problem ?? (left.has("mail_read") ? "mail_left_out" : null),
    ...(left.has("mail_drafts") && { drafts: "drafts_left_out" }),
    ...(left.has("mail_labels") && { labels: "labels_left_out" }),
    ...asked("mail_send", "sending"),
    ...(choice.organize && asked("mail_organize", "organizing")),
    ...(choice.auto_reply && asked("mail_auto_reply", "autoReply")),
  };
}

/** Drive's part: each permission of your choice, then the folders you picked. */
export function driveFound({
  drive,
  connection,
}: Pick<Tried, "connection"> & { drive: Schemas["DriveTest"] }) {
  const { sees, write } = connection.drive;
  const left = new Set(connection.missing);
  if (drive.problem?.permission) left.add(drive.problem.permission);
  const problem = drive.problem?.problem === "permission_missing" ? null : problemOf(drive.problem);
  const asked = (permission: Schemas["Permission"], check: GoogleCheck): Checked["found"] => {
    if (left.has(permission)) return { [check]: LEFT_OUT[permission] };
    return problem ? {} : { [check]: null };
  };
  const wide = sees === "folders" || sees === "all";
  const lost = drive.folders.some(({ name }) => name === null);
  const found: Checked["found"] = {
    ...asked("drive_files", "files"),
    ...(problem && { files: problem }),
    ...(sees === "meet" && asked("drive_meet", "meetNotes")),
    ...(wide &&
      (write ? asked("drive_write", "filingFiles") : asked("drive_read", "readingFiles"))),
    // Without the permission, or an answer, nothing is known of them
    ...(!drive.problem && drive.folders.length > 0 && { folders: lost ? "folder_lost" : null }),
  };
  return found;
}

function sendingOf({ mail, connection }: Tried): Checked["sending"] {
  if (!mail) return null;
  const granted = connection.granted.includes("mail_send");
  return { could: mail.can_send, chosen: connection.mail.choice.send, granted };
}

const OF_THE_SIGN_IN = new Set<CheckFound>(["sign_in_ended", "app_refused", "organization"]);

async function testDrive(connection: Tried["connection"]): Promise<Checked["found"]> {
  return driveFound({ drive: await driveQuery(connection).queryFn(), connection });
}

async function runChecks(id: string, answer: Answer): Promise<Checked> {
  const at = { params: { path: { connection_id: id } } };
  const { value } = await send((init) =>
    api.POST("/api/connections/{connection_id}/test", { ...at, ...init }),
  );
  const calendars = problemOf(value.problem);
  const contacts = problemOf(value.contacts);
  const mail = mailFound(value);
  // The whole sign-in is at fault: Drive has nothing of its own to say
  const drive = OF_THE_SIGN_IN.has(calendars) ? {} : await testDrive(value.connection);
  const sending = sendingOf(value);
  // Nothing more can work, and the rest fails for the same reason unless it is its own
  if (calendars) {
    const own = contacts !== calendars && { contacts };
    return {
      found: {
        calendars,
        ...(mail.mail !== calendars && mail),
        ...(drive.files !== calendars && drive),
        ...own,
      },
      jessCalendar: null,
      sending,
    };
  }
  const { value: setup } = await send((init) =>
    api.POST("/api/connections/{connection_id}/jess-calendar", { ...at, body: answer, ...init }),
  );
  const { value: writes } = await send((init) =>
    api.POST("/api/connections/{connection_id}/test-writes", { ...at, ...init }),
  );
  const travel = writeFound(writes.travel);
  if (setup.state === "ask")
    return {
      found: { calendars, travel, ...mail, ...drive, contacts },
      jessCalendar: setup,
      sending,
    };
  const jessCalendar =
    setup.state === "problem" ? problemOf(setup.problem) : writeFound(writes.jess_calendar);
  return {
    found: { calendars, jessCalendar, travel, ...mail, ...drive, contacts },
    jessCalendar: setup,
    sending,
  };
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
