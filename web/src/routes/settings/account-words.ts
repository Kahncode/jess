// The words of a connected account (setup-connections.js, setup-0-google.js; features §18b): what it is called, how it
// is, why it can't be read and what fixes that, and why a sign-in was refused. Written here from the typed problem.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import type { Status } from "@/components/surfaces";
import type { Account } from "@/routes/settings/connections-data";
import { inSentence } from "@/routes/settings/device-names";

export type Problem = Schemas["Problem"];

const PROVIDERS: Record<Schemas["Provider"], string> = { google: "Google" };

/** "Google, personal account": what it is called, whatever its address. */
export const labelOf = ({ provider, kind }: Account) => `${PROVIDERS[provider]}, ${kind} account`;

/** Its address, once it was read. */
export function addressOf(account: Account): string | null {
  return account.name === labelOf(account) ? null : account.name;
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

/** How it is, in the list: "Working", "Failed", "Ends Friday". */
export function healthOf(format: Formatter, account: Account): { status: Status; text: string } {
  if (account.problem === "not_signed_in") return { status: "failed", text: "Not signed in" };
  if (account.health === "broken") return { status: "failed", text: "Failed" };
  if (account.health === "expiring" && account.ends_at)
    return { status: "soon", text: `Ends ${inSentence(format.day(account.ends_at))}` };
  return { status: "done", text: "Working" };
}

const RELATIVE = new Set(["Today", "Tomorrow", "Yesterday"]);

/** Of a moment, in a sentence: "today at 08:12", "on Tue 22/12 at 08:12". */
export function dayAndTime(format: Formatter, at: string): string {
  const day = format.day(at);
  return `${RELATIVE.has(day) ? inSentence(day) : `on ${format.shortDay(at)}`} at ${format.time(at)}`;
}

/** The line under its name: its space, then when it was read, when its sign-in ends, or since when it failed. */
export function subOf(format: Formatter, account: Account, space: string | undefined): string {
  const about = space ? `For everything in ${space}.` : "";
  return [about, howItGoes(format, account)].filter(Boolean).join(" ");
}

function howItGoes(format: Formatter, account: Account): string {
  if (account.health === "broken")
    return account.broken_since
      ? `Failed since ${format.time(account.broken_since)} ${dayOf(format, account.broken_since)}.`
      : "Not read yet.";
  if (account.health === "expiring" && account.ends_at)
    return `The sign-in ends on ${format.shortDay(account.ends_at)}.`;
  return account.last_read_at ? `Read ${inSentence(format.ago(account.last_read_at))}.` : "";
}

function dayOf(format: Formatter, at: string): string {
  const day = format.day(at);
  return RELATIVE.has(day) ? inSentence(day) : `on ${format.shortDay(at)}`;
}

/** Why a sign-in was refused, by the code the way back brings (jess/api/oauth.py). */
export function refusedSignIn(code: string, account: Account | undefined): string {
  if (code === "other_account") {
    const address = account && addressOf(account);
    const which = address ? `This one is ${address}. ` : "";
    return `You signed in with another account, so nothing changed. ${which}Sign in again with the same account as before.`;
  }
  return REFUSED[code] ?? "The sign-in didn't work, and nothing changed. Reconnect to try again.";
}

const REFUSED: Readonly<Record<string, string>> = {
  state_refused: "That sign-in was too old, or used already. Nothing changed. Start it again.",
  sign_in_cancelled: "You stopped at Google, so nothing changed.",
  account_connected: "That account is connected here already, so nothing changed.",
  client_refused: "Google refuses its app's client ID or secret. Bring me its two codes again.",
  sign_in_refused:
    "Google refused the sign-in, or a box I need was left unticked. Sign in again, and leave every box ticked.",
  refused_by_organization: `Google refused the sign-in because of a rule your admin set. ${FIX.refused_by_organization}`,
  sign_in_ended: "Google ended the sign-in as soon as it began. Sign in again.",
  no_address:
    "I don't know my own address, so Google can't send you back. Set JESS_ADDRESS on your server, then sign in again.",
  secrets_unavailable: "My vault doesn't answer, so I couldn't keep the sign-in. Try again.",
  vault_cannot_open: "I can't open my vault, so I couldn't keep the sign-in.",
  not_found: "That account was removed before the sign-in ended.",
  updating: "I'm updating, back shortly. Sign in again then.",
};
