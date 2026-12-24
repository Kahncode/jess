// A Google account's guide (features §18b, tech §5.1): your own Google app, its two codes, its APIs, then the sign-in
// (setup-0-google.js). Each account has its own app, made by its owner (D69).

import type { Schemas } from "@/api/client";
import type { Guide, GuideStep, Sentence } from "@/guides/guide";

export type GoogleField = "client_id" | "client_secret";
type AccountKind = Schemas["AccountKind"];

// Where Google sends the browser back (shared/sign_in_contract.py, REDIRECT_PATH)
const REDIRECT_PATH = "/oauth/google/callback";

const CONSOLE = "https://console.cloud.google.com";
const CREATE = { text: "Google, Create a client", href: `${CONSOLE}/auth/clients/create` };
export const CALENDAR_API = {
  text: "Google Calendar API",
  href: `${CONSOLE}/apis/library/calendar-json.googleapis.com`,
};
const PEOPLE_API = { text: "People API", href: `${CONSOLE}/apis/library/people.googleapis.com` };

const MAKE: Record<AccountKind, { title: string; line: Sentence }> = {
  personal: {
    title: "Make your own Google app",
    line: [
      "Open ",
      CREATE,
      ", signed in with the account you want to connect. Choose Web application and add this address. Only that account can use it, so Google has nothing to review.",
    ],
  },
  work: {
    title: "Make an app inside your organization",
    line: [
      "Open ",
      CREATE,
      ", signed in with your work account. Make an Internal app, then a Web application client with this address. Your admin may have to allow it.",
    ],
  },
};

const CODES: GuideStep<GoogleField> = {
  title: "Bring me its two codes",
  line: ["Google shows the secret only once."],
  fields: [
    {
      id: "client_id",
      label: "Client ID",
      placeholder: "Ends in apps.googleusercontent.com",
      pattern: {
        source: "\\s*[0-9]{6,20}(-[a-z0-9_]{1,100})?\\.apps\\.googleusercontent\\.com\\s*",
        words: "The whole client ID, ending in apps.googleusercontent.com",
      },
    },
    { id: "client_secret", label: "Client secret", secret: true },
  ],
};

/** `origin`: Jess's address, which Google sends the browser back to. */
export function googleGuide(kind: AccountKind, origin: string): Guide<GoogleField> {
  return {
    id: `google-${kind}`,
    name: `Google, ${kind} account`,
    steps: [
      { ...MAKE[kind], copy: [{ label: "Address", value: `${origin}${REDIRECT_PATH}` }] },
      CODES,
      {
        title: "Turn on calendars and contacts",
        line: [
          "Turn on ",
          CALENDAR_API,
          " and ",
          PEOPLE_API,
          ", which is your contacts. New Google apps start with everything off.",
        ],
      },
      {
        title: "Sign in",
        line: ["Leave every box ticked. I ask for calendars and contacts only."],
      },
    ],
    test: { signIn: "Sign in at Google" },
  };
}
