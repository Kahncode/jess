// What a journey does at the fake Google (tests/fake_google/server.py): its state, and what stops working there.

import type { APIRequestContext, APIResponse } from "@playwright/test";

import { GOOGLE } from "./stack";

/** The account there from the start: the recorded one. */
export const ACCOUNT = "1001";
/** The app a person makes in Google Cloud, as the fake Google knows it. All invented. */
export const APP = {
  client_id: "123456789012-abc123.apps.googleusercontent.com",
  client_secret: "invented-client-secret-51c7",
};

interface Switches {
  /** The APIs switched off in the app's project. */
  switched_off?: ("calendar" | "people" | "gmail")[];
  /** The calendars whose events don't answer, by id. */
  unreachable?: string[];
  /** Seconds the next sign-ins last, 0 for good. */
  lasts?: number;
}

type Content = Record<string, unknown>;

/** An event as Google has it. */
export interface Held {
  id: string;
  title: string;
  starts: Date;
  ends: Date;
  /** Jess wrote it. */
  byJess: boolean;
}

interface GoogleEvent extends Content {
  id: string;
  summary: string;
  start: { dateTime: string };
  end: { dateTime: string };
}

/** An email as Gmail has it. */
export interface Mail {
  thread: string;
  to: string;
  subject: string;
  text: string;
}

interface GmailMessage {
  threadId: string;
  payload: { headers: { name: string; value: string }[]; body: { data: string } };
}

/** From when to when, as an event at Google says it. */
export const lasting = (starts: Date, ends: Date) => ({
  start: { dateTime: starts.toISOString() },
  end: { dateTime: ends.toISOString() },
});

export class Google {
  private readonly request: APIRequestContext;

  constructor(request: APIRequestContext) {
    this.request = request;
  }

  reset = () => this.tell("POST", "reset");
  switch = (switches: Switches) => this.tell("PATCH", "switches", switches);
  /** Another account to sign in with. `calendars`: its entries of Google's calendar list. */
  addAccount = (id: string, calendars: Content[]) => this.tell("PUT", at(id), { calendars });
  /** As when you remove Jess's access at Google. */
  endSignIn = (id = ACCOUNT) => this.tell("POST", `${at(id)}/end-sign-in`);
  expireSyncTokens = (id = ACCOUNT) => this.tell("POST", `${at(id)}/expire-sync-tokens`);
  /** Add or change an event in Google. `calendar`: its id, or `primary`. */
  putEvent = (calendar: string, event: string, content: Content, id = ACCOUNT) =>
    this.tell(
      "PUT",
      `${at(id)}/calendars/${encodeURIComponent(calendar)}/events/${event}`,
      content,
    );
  deleteEvent = (calendar: string, event: string, id = ACCOUNT) =>
    this.tell("DELETE", `${at(id)}/calendars/${encodeURIComponent(calendar)}/events/${event}`);
  /** What a calendar holds, the earliest first. Of events at times. */
  events = async (calendar: string, id = ACCOUNT): Promise<Held[]> =>
    (await this.held(calendar, id))
      .map((each) => ({
        id: each.id,
        title: each.summary,
        starts: new Date(each.start.dateTime),
        ends: new Date(each.end.dateTime),
        byJess: "extendedProperties" in each,
      }))
      .sort((one, other) => one.starts.getTime() - other.starts.getTime());
  /** Move an event in Google, as you do there: the rest of it stays. */
  moveEvent = async (
    calendar: string,
    event: string,
    starts: Date,
    ends: Date,
    id = ACCOUNT,
  ): Promise<void> => {
    const there = (await this.held(calendar, id)).find((each) => each.id === event);
    if (!there) throw new Error(`No event ${event} in ${calendar}`);
    await this.putEvent(calendar, event, { ...there, ...lasting(starts, ends) }, id);
  };
  /** A place Google Maps finds. Home is at 50.85, 4.35. */
  putPlace = (
    place: string,
    content: { name: string; street: string; latitude: number; longitude: number },
  ) => this.tell("PUT", `places/${place}`, content);
  putContact = (contact: string, content: Content, id = ACCOUNT) =>
    this.tell("PUT", `${at(id)}/contacts/${contact}`, content);
  /** An email arrives. `sender`: `Name <address>`. Its id, which is its thread's when it begins one. */
  receiveEmail = async (
    email: { sender: string; subject: string; text: string; thread?: string },
    id = ACCOUNT,
  ): Promise<string> =>
    (await (await this.ask("POST", `${at(id)}/emails`, email)).json()) as string;
  /** Every email there is this many days older. For Jess too: `passDays` of letters.ts. */
  ageEmails = (days: number, id = ACCOUNT) => this.tell("POST", `${at(id)}/pass-days`, { days });
  /** The drafts in Gmail. */
  drafts = async (id = ACCOUNT): Promise<Mail[]> => {
    const drafts = (await (await this.ask("GET", `${at(id)}/drafts`)).json()) as {
      message: GmailMessage;
    }[];
    return drafts.map(({ message }) => mailOf(message));
  };
  /** What is in Gmail's Sent, the oldest first. */
  sent = async (id = ACCOUNT): Promise<Mail[]> => {
    const sent = (await (await this.ask("GET", `${at(id)}/sent`)).json()) as GmailMessage[];
    return sent.map(mailOf);
  };

  private async held(calendar: string, id: string): Promise<GoogleEvent[]> {
    const path = `${at(id)}/calendars/${encodeURIComponent(calendar)}/events`;
    return (await (await this.ask("GET", path)).json()) as GoogleEvent[];
  }

  private async tell(method: string, path: string, data?: object): Promise<void> {
    await this.ask(method, path, data);
  }

  private async ask(method: string, path: string, data?: object): Promise<APIResponse> {
    const answer = await this.request.fetch(`${GOOGLE}/control/${path}`, {
      method,
      ...(data && { data }),
    });
    if (!answer.ok()) throw new Error(`The fake Google refused ${path}: ${await answer.text()}`);
    return answer;
  }
}

const at = (id: string) => `accounts/${id}`;

function mailOf({ threadId, payload }: GmailMessage): Mail {
  const header = (name: string) => payload.headers.find((each) => each.name === name)?.value ?? "";
  const text = Buffer.from(payload.body.data, "base64url").toString("utf8").trim();
  return { thread: threadId, to: header("To"), subject: header("Subject"), text };
}
