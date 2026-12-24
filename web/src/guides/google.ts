// The two guides to connect a Google account (setup-0-google.js; tech §5.1, D69): your own app for a personal account, an
// app inside the organization for a work one. Each address is one Google's documentation gives; the page that switches an
// API on in a given project is the one Google's own answer names when it is off.

import type { Schemas } from "@/api/client";
import type { Guide, GuideTest, Sentence } from "@/guides/guide";
import { JESS_CALENDAR } from "@/lib/jess-calendar";

export type GoogleKind = Schemas["AccountKind"];
export type GoogleField = "clientId" | "clientSecret";
export type GoogleCheck = "calendars" | "jessCalendar" | "travel" | "contacts";
export type GoogleProblem =
  | "calendars_off"
  | "contacts_off"
  | "calendars_left_out"
  | "jess_calendar_left_out"
  | "travel_left_out"
  | "contacts_left_out"
  | "app_refused"
  | "sign_in_ended"
  | "organization";
export type GoogleGuide = Guide<GoogleField, GoogleCheck, GoogleProblem> & {
  test: GuideTest<GoogleCheck, GoogleProblem>;
};

export interface GooglePlace {
  /** Where Google sends you back: Jess's own address, exactly as it is registered. */
  address: string;
  /** The number of the app's project, once its client ID is known. */
  project: string | null;
}

/** The number of the project an app belongs to, which begins its client ID; null for anything else. */
export function projectOf(clientId: string): string | null {
  return /^\s*([0-9]{6,20})[-.]/.exec(clientId)?.[1] ?? null;
}

/** Google's page that switches an API on, in this project once it is known. */
export function switchOn(api: string, project: string | null): string {
  return project
    ? `https://console.developers.google.com/apis/api/${api}/overview?project=${project}`
    : `https://console.cloud.google.com/flows/enableapi?apiid=${api}`;
}

/** What the calendars are read through, and its page. */
export function calendarApi(project: string | null) {
  return { text: "Google Calendar API", href: switchOn("calendar-json.googleapis.com", project) };
}

const MAKE: Record<GoogleKind, { title: string; line: Sentence }> = {
  personal: {
    title: "Make your own Google app",
    line: [
      "Open ",
      {
        text: "Google, Create a client",
        href: "https://console.cloud.google.com/auth/overview/personal",
      },
      ", signed in with the account you want to connect. Choose Web application and add this address. Only that account can use it, so Google has nothing to review.",
    ],
  },
  work: {
    title: "Make an app inside your organization",
    line: [
      "Open ",
      {
        text: "Google, Create a client",
        href: "https://console.developers.google.com/auth/clients",
      },
      ", signed in with your work account. Make an Internal app, then a Web application client with this address. Your admin may have to allow it.",
    ],
  },
};

const FIELDS = [
  {
    id: "clientId",
    label: "Client ID",
    placeholder: "Ends in apps.googleusercontent.com",
    pattern: {
      source: "\\s*[0-9]{6,20}(-[a-z0-9_]{1,100})?\\.apps\\.googleusercontent\\.com\\s*",
      words: "The whole client ID, ending in apps.googleusercontent.com",
    },
  },
  { id: "clientSecret", label: "Client secret", secret: true },
] as const;

const UNTICKED = "That box was left unticked when you signed in.";

type Problems = GoogleGuide["test"]["problems"];

const off = (text: string, href: string): Sentence => [
  "Turn on ",
  { text, href },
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
} satisfies Partial<Problems>;

function testOf(calendar: string, people: string): GuideTest<GoogleCheck, GoogleProblem> {
  return {
    button: "Sign in at Google",
    checks: {
      calendars: { text: "I can read your calendars" },
      jessCalendar: { text: `I can write to the ${JESS_CALENDAR} calendar` },
      travel: { text: "I can add travel time", note: "In your main calendar, marked busy" },
      contacts: { text: "I can read your contacts", note: "Read only" },
    },
    problems: {
      calendars_off: {
        text: "Calendars are off in your Google app",
        note: off("Google Calendar API", calendar),
        step: 3,
      },
      contacts_off: {
        text: "Contacts are off in your Google app",
        note: off("People API", people),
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

export function googleGuide(kind: GoogleKind, { address, project }: GooglePlace): GoogleGuide {
  const calendar = calendarApi(project);
  const people = switchOn("people.googleapis.com", project);
  return {
    id: `google-${kind}`,
    name: kind === "personal" ? "Google, personal account" : "Google, work account",
    steps: [
      { ...MAKE[kind], copy: [{ value: address }] },
      {
        title: "Bring me its two codes",
        line: ["Google shows the secret only once."],
        fields: FIELDS,
      },
      {
        title: "Turn on calendars and contacts",
        line: [
          "Turn on ",
          calendar,
          " and ",
          { text: "People API", href: people },
          ", which is your contacts. New Google apps start with everything off.",
        ],
      },
      {
        title: "Sign in",
        line: [
          "Leave every box ticked. I ask for calendars and contacts only. Mail can wait until you want it.",
        ],
      },
    ],
    test: testOf(calendar.href, people),
  };
}
