// The two guides to connect a Google account (setup-0-google.js; tech §5.1, D69): your own app for a personal account, an
// app inside the organization for a work one. Each address is one Google's documentation gives; the page that switches an
// API on in a given project is the one Google's own answer names when it is off.

import type { Schemas } from "@/api/client";
import { type GoogleCheck, type GoogleProblem, testOf } from "@/guides/google-test";
import type { Guide, GuideTest, Sentence } from "@/guides/guide";

export type GoogleKind = Schemas["AccountKind"];
export type GoogleField = "clientId" | "clientSecret";
export type GoogleGuide = Guide<GoogleField, GoogleCheck, GoogleProblem> & {
  test: GuideTest<GoogleCheck, GoogleProblem>;
};

export interface GooglePlace {
  /** Where Google sends you back: Jess's own address, exactly as it is registered. */
  address: string;
  /** The number of the app's project, once its client ID is known. */
  project: string | null;
  /** You use mail in this account: its API is to be switched on too. */
  mail: boolean;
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

/** What the mail is read through, and its page. */
export function mailApi(project: string | null) {
  return { text: "Gmail API", href: switchOn("gmail.googleapis.com", project) };
}

/** What files in Drive are read through, and its page. */
function driveApi(project: string | null) {
  return { text: "Google Drive API", href: switchOn("drive.googleapis.com", project) };
}

/** What contacts are read through, and its page. */
function peopleApi(project: string | null) {
  return { text: "People API", href: switchOn("people.googleapis.com", project) };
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

/** The APIs to switch on: Gmail's only with mail. */
function switchOnStep({ mail, project }: GooglePlace): GoogleGuide["steps"][number] {
  return {
    title: `Turn on calendars, ${mail ? "mail, " : ""}files and contacts`,
    line: [
      "Turn on ",
      calendarApi(project),
      ...(mail ? [", ", mailApi(project)] : []),
      ", ",
      driveApi(project),
      " and ",
      peopleApi(project),
      ", which is your contacts. New Google apps start with everything off.",
    ],
  };
}

export function googleGuide(kind: GoogleKind, place: GooglePlace): GoogleGuide {
  const { address, project } = place;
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
      switchOnStep(place),
      {
        title: "Sign in",
        line: ["Leave every box ticked. I ask Google only for what is on here."],
      },
    ],
    test: testOf({
      calendars: calendarApi(project),
      mail: mailApi(project),
      files: driveApi(project),
      contacts: peopleApi(project),
    }),
  };
}
