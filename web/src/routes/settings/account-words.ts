// The words of a connected account (setup-connections.js, setup-0-google.js; features §18b): what it is called, how it
// is, why it can't be read and what fixes that, and why a sign-in was refused. Written here from the typed problem.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { accountName, type Connection, signInText } from "@/routes/connect/data";
import { inSentence } from "@/routes/settings/device-names";

export type Problem = Schemas["Problem"];

/** Its address, once it was read. */
export function addressOf(account: Connection): string | null {
  return account.name === accountName(account.kind) ? null : account.name;
}

export const WHY: Record<Problem, string> = {
  not_signed_in: "I'm not signed in to it.",
  sign_in_ended: "Its sign-in ended.",
  client_refused: "Google refuses its app's client ID or secret.",
  permission_missing: "A permission was left out at the sign-in.",
  api_switched_off: "Calendars are switched off in its Google app.",
  refused_by_organization: "Its organization doesn't allow it.",
  rate_limited: "Google asked me to wait.",
  unreachable: "Google isn't answering.",
  calendar_closed: "Google doesn't let this account read it any more.",
};

/** What fixes it. */
export const FIX: Record<Problem, string> = {
  not_signed_in: "Sign in at Google, and I carry on from there.",
  sign_in_ended:
    "Nothing is lost: sign in again and I carry on from there. Changing your Google password does this, and so does removing my access there.",
  client_refused: "Bring me its two codes again, then sign in.",
  permission_missing: "Sign in again, and leave every box ticked.",
  api_switched_off:
    "Turn on Google Calendar API there, then reconnect. Google can take a few minutes.",
  refused_by_organization:
    "Ask your admin to allow the app under Security, API controls, App access control, then reconnect.",
  rate_limited: "I try again by myself.",
  unreachable: "I try again by myself.",
  calendar_closed: "Share it with this account again in Google, then reconnect.",
};

const RELATIVE = new Set(["Today", "Tomorrow", "Yesterday"]);

/** Of a moment, in a sentence: "today at 08:12", "on Tue 22/12 at 08:12". */
export function dayAndTime(format: Formatter, at: string): string {
  const day = format.day(at);
  return `${RELATIVE.has(day) ? inSentence(day) : `on ${format.shortDay(at)}`} at ${format.time(at)}`;
}

/** The line under its name: `about`, its space, then when it was read, when its sign-in ends, or since when it failed. */
export function subOf(format: Formatter, account: Connection, about: string): string {
  return [about, howItGoes(format, account)].filter(Boolean).join(" ");
}

function howItGoes(format: Formatter, account: Connection): string {
  if (account.broken_since)
    return `Failed since ${format.time(account.broken_since)} ${dayOf(format, account.broken_since)}.`;
  if (account.health === "expiring" && account.ends_at)
    return `The sign-in ends on ${format.shortDay(account.ends_at)}.`;
  return account.last_read_at ? `Read ${inSentence(format.ago(account.last_read_at))}.` : "";
}

function dayOf(format: Formatter, at: string): string {
  const day = format.day(at);
  return RELATIVE.has(day) ? inSentence(day) : `on ${format.shortDay(at)}`;
}

/** Why a sign-in was refused, by the code the way back brings (jess/api/oauth.py). */
export function refusedSignIn(code: string, account: Connection | undefined): string {
  if (code === "other_account") {
    const address = account && addressOf(account);
    const which = address ? `This one is ${address}. ` : "";
    return `You signed in with another account, so nothing changed. ${which}Sign in again with the same account as before.`;
  }
  return REFUSED[code] ?? signInText(code);
}

// Where an account that worked before needs other words than one being set up
const REFUSED: Readonly<Record<string, string>> = {
  sign_in_cancelled: "You stopped at Google, so nothing changed.",
  account_connected: "That account is connected here already, so nothing changed.",
  sign_in_refused:
    "Google refused the sign-in, or a box I need was left unticked. Sign in again, and leave every box ticked.",
  not_found: "That account was removed before the sign-in ended.",
};
