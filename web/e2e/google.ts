// What a journey does at the fake Google (tests/fake_google/server.py): its state, and what stops working there.

import type { APIRequestContext } from "@playwright/test";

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
  switched_off?: ("calendar" | "people")[];
  /** The calendars whose events don't answer, by id. */
  unreachable?: string[];
  /** Seconds the next sign-ins last, 0 for good. */
  lasts?: number;
}

type Content = Record<string, unknown>;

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
  putContact = (contact: string, content: Content, id = ACCOUNT) =>
    this.tell("PUT", `${at(id)}/contacts/${contact}`, content);

  private async tell(method: string, path: string, data?: object): Promise<void> {
    const answer = await this.request.fetch(`${GOOGLE}/control/${path}`, {
      method,
      ...(data && { data }),
    });
    if (!answer.ok()) throw new Error(`The fake Google refused ${path}: ${await answer.text()}`);
  }
}

const at = (id: string) => `accounts/${id}`;
