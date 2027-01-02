// What the test after a Google sign-in checks, in the guide's words: what works, and what is missing with the step that
// fixes it.

import type { GuideTest, Sentence } from "@/guides/guide";
import { JESS_CALENDAR } from "@/lib/jess-calendar";

export type GoogleCheck =
  | "calendars"
  | "jessCalendar"
  | "travel"
  | "mail"
  | "drafts"
  | "labels"
  | "sending"
  | "organizing"
  | "autoReply"
  | "files"
  | "meetNotes"
  | "readingFiles"
  | "filingFiles"
  | "folders"
  | "contacts";
export type GoogleProblem =
  | "calendars_off"
  | "contacts_off"
  | "mail_off"
  | "files_off"
  | "calendars_left_out"
  | "jess_calendar_left_out"
  | "travel_left_out"
  | "contacts_left_out"
  | "mail_left_out"
  | "drafts_left_out"
  | "labels_left_out"
  | "sending_left_out"
  | "organizing_left_out"
  | "auto_reply_left_out"
  | "files_left_out"
  | "meet_notes_left_out"
  | "reading_files_left_out"
  | "filing_files_left_out"
  | "app_refused"
  | "sign_in_ended"
  | "organization";

const UNTICKED = "That box was left unticked when you signed in.";

type Problems = GuideTest<GoogleCheck, GoogleProblem>["problems"];

/** Google's page that switches an API on, by its name. */
interface Api {
  text: string;
  href: string;
}

const off = (api: Api): Sentence => [
  "Turn on ",
  api,
  ", then test again. Google can take a few minutes.",
];

const LEFT_OUT = {
  calendars_left_out: {
    text: "I can't read your calendars",
    note: `${UNTICKED} I need it to plan around them.`,
    step: 4,
    again: true,
  },
  jess_calendar_left_out: {
    text: `I can't write to the ${JESS_CALENDAR} calendar`,
    note: `${UNTICKED} I need it to show your planned tasks.`,
    step: 4,
    again: true,
  },
  travel_left_out: {
    text: "I can't add travel time",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  contacts_left_out: {
    text: "I can't read your contacts",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  mail_left_out: {
    text: "I can't read your mail",
    note: `${UNTICKED} Your calendars work without it.`,
    step: 4,
    again: true,
  },
  drafts_left_out: {
    text: "I can't write drafts",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  labels_left_out: {
    text: "I can't use my labels in your mail",
    note: `${UNTICKED} You hand me an email with them.`,
    step: 4,
    again: true,
  },
  sending_left_out: {
    text: "I can't send mail",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  organizing_left_out: {
    text: "I can't label or archive",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  auto_reply_left_out: {
    text: "I can't turn on automatic replies",
    note: `${UNTICKED} I can still write one for you to copy.`,
    step: 4,
    again: true,
  },
  files_left_out: {
    text: "I can't keep files in your Drive",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  meet_notes_left_out: {
    text: "I can't read your notes from Google Meet",
    note: `${UNTICKED} Everything else works without it.`,
    step: 4,
    again: true,
  },
  reading_files_left_out: {
    text: "I can't read what you chose in Drive",
    note: `${UNTICKED} The files I make work without it.`,
    step: 4,
    again: true,
  },
  filing_files_left_out: {
    text: "I can't read or file things in Drive",
    note: `${UNTICKED} The files I make work without it.`,
    step: 4,
    again: true,
  },
} satisfies Partial<Problems>;

const CHECKS: GuideTest<GoogleCheck, GoogleProblem>["checks"] = {
  calendars: { text: "I can read your calendars" },
  jessCalendar: { text: `I can write to the ${JESS_CALENDAR} calendar` },
  travel: { text: "I can add travel time", note: "In your main calendar, marked busy" },
  mail: {
    text: "I can read your mail and write drafts",
    note: "I wrote a draft and removed it",
  },
  drafts: { text: "I can write drafts" },
  labels: { text: "I can use my labels in your mail" },
  sending: { text: "I can send mail", note: "I ask first, unless you allow someone by name" },
  organizing: { text: "I can label and archive", note: "I ask first, until you say I needn't" },
  autoReply: { text: "I can turn on automatic replies", note: "I show you the text first" },
  files: { text: "I can keep files in your Drive", note: "Only those I make" },
  meetNotes: { text: "I can read your notes from Google Meet" },
  readingFiles: { text: "I can read what you chose in Drive" },
  filingFiles: { text: "I can read and file things where you chose in Drive" },
  folders: { text: "I can find the folders you picked" },
  contacts: { text: "I can read your contacts", note: "Read only" },
};

export function testOf(
  apis: Record<"calendars" | "mail" | "files" | "contacts", Api>,
): GuideTest<GoogleCheck, GoogleProblem> {
  return {
    button: "Sign in at Google",
    checks: CHECKS,
    problems: {
      calendars_off: {
        text: "Calendars are off in your Google app",
        note: off(apis.calendars),
        step: 3,
      },
      contacts_off: {
        text: "Contacts are off in your Google app",
        note: off(apis.contacts),
        step: 3,
      },
      mail_off: {
        text: "Mail is off in your Google app",
        note: off(apis.mail),
        step: 3,
      },
      files_off: {
        text: "Drive is off in your Google app",
        note: off(apis.files),
        step: 3,
      },
      ...LEFT_OUT,
      app_refused: {
        text: "Google doesn't accept your app's two codes",
        note: "Bring me both again, as in step 2.",
        step: 2,
      },
      sign_in_ended: {
        text: "The sign-in has ended",
        note: "I kept everything I read. Sign in again to go on.",
        step: 4,
        again: true,
      },
      organization: {
        text: "Your organization doesn't allow it yet",
        note: "Your admin may have to allow the app of step 1.",
        step: 1,
      },
    },
  };
}
