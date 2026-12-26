// What connecting an account reads, and its words: each account's name and health, the space it is likely for, and why a
// sign-in or a write was refused.

import { useQuery } from "@tanstack/react-query";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import type { Status } from "@/components/surfaces";
import type { GoogleKind } from "@/guides/google";
import type { Formatter } from "@/lib/format";
import { type ConnectSearch, NEW_GOOGLE } from "@/routes/connect/search";
import { isWaiting } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { inSentence } from "@/routes/settings/device-names";
import { liveQuery } from "@/shell/live";
import { spacesQuery } from "@/shell/queries";

export type Connection = Schemas["ConnectionView"];

const READ_AGAIN_MS = 60_000;

export const connectionsQuery = {
  ...liveQuery({
    queryKey: ["connections"],
    queryFn: async () => dataOf(await api.GET("/api/connections")),
    // Its secrets are in it: their changes have their entry in Activity
    tables: ["connections", "calendars", "change_sets", "calendar_events"],
  }),
  // A reading that found nothing new says so nowhere: "Read 2 min ago" would grow old
  refetchInterval: READ_AGAIN_MS,
};

const NOT_YET_MS = 5000;

/** How many events each account's calendars hold ahead; asked again until they were read. */
export const aheadQuery = {
  ...liveQuery({
    queryKey: ["calendar", "ahead"],
    queryFn: async () => dataOf(await api.GET("/api/calendar/ahead")),
    tables: ["calendars", "calendar_events"],
  }),
  refetchInterval: (query: { state: { data?: Schemas["EventsAhead"][] | undefined } }) =>
    query.state.data?.some(({ events }) => events === null) ? NOT_YET_MS : false,
};

export function accountName(kind: GoogleKind): string {
  return `Google, ${kind} account`;
}

/** An account that was read once is connected, whatever happened to it since. */
export function isConnected(connection: Connection): boolean {
  return connection.last_read_at !== null;
}

/** "For everything in Work." */
export function useForSpace(spaceId: string): string {
  const { data: spaces } = useQuery(spacesQuery);
  const space = spaces?.find(({ id }) => id === spaceId);
  return space ? `For everything in ${space.name}.` : "";
}

/** Its health, in a word or two, with its dot. */
export function healthOf(
  connection: Connection,
  format: Formatter,
): { status: Status; text: string } {
  if (connection.health === "working") return { status: "done", text: "Working" };
  if (connection.health === "expiring" && connection.ends_at)
    return { status: "soon", text: `Ends ${inSentence(format.day(connection.ends_at))}` };
  return connection.problem === "not_signed_in" && !isConnected(connection)
    ? { status: "soon", text: "Not finished" }
    : { status: "failed", text: "Failed" };
}

export interface SpaceChoice {
  /** Null for one to make with the account: you have none yet. */
  id: string | null;
  name: string;
}

/** The spaces an account may be for: yours, or the first two, made when one is needed. */
export function spaceChoices(spaces: readonly { id: string; name: string }[]): SpaceChoice[] {
  if (spaces.length) return spaces.map(({ id, name }) => ({ id, name }));
  return [
    { id: null, name: "Work" },
    { id: null, name: "Personal" },
  ];
}

/** The space an account of this kind is for, as far as the names tell; undefined when they don't. */
export function spaceFor(kind: GoogleKind, choices: readonly SpaceChoice[]) {
  if (choices.length === 1) return choices[0];
  return choices.find(({ name }) => name.trim().toLowerCase() === kind);
}

/** A choice made earlier, among the spaces there are now: one to make then may have been made since. */
export function chosenAmong(choices: readonly SpaceChoice[], { id, name }: SpaceChoice) {
  return choices.find((each) => (id === null ? each.name === name : each.id === id));
}

/** Why a sign-in failed (`SignInRefusal`, shared/sign_in_contract.py), in words that say what to do. */
const SIGN_IN: Readonly<Record<string, string>> = {
  sign_in_cancelled:
    "You stopped the sign-in at Google. What you entered is saved: sign in whenever you want.",
  client_refused:
    "Google doesn't accept these two codes. Copy both again from the app of step 1, and enter them in step 2.",
  state_refused: "That sign-in took too long, or was used already. Sign in again.",
  sign_in_refused: "Google didn't finish the sign-in. Sign in again.",
  sign_in_ended: "Google ended the sign-in. Sign in again.",
  other_account:
    "You signed in with another account than this one's. Sign in again with the right one.",
  account_connected: "That account is connected already. Sign in with another one.",
  more_than_on:
    "Google gave back a permission you turned off, so I didn't keep that sign-in. Sign in again: I'll ask only for what is on.",
  refused_by_organization: "Your organization doesn't allow it yet.",
  no_address: "I don't know my own address, so Google can't send you back. Set it on your server.",
  no_answer: "Google didn't answer. Sign in again in a moment.",
  secrets_unavailable: "My vault doesn't answer. Sign in again in a moment.",
  vault_cannot_open: "I can't open my vault, so I can't keep a sign-in.",
  updating: "I'm updating, back shortly. Sign in again then.",
};

export function signInText(refusal: string): string {
  return SIGN_IN[refusal] ?? "The sign-in didn't work. Try again.";
}

const REFUSED = {
  invalid_value:
    "These don't look like Google's two codes. Copy both again, and enter them in step 2.",
  signed_in_already: "This account signed in already, so its kind and its space stay.",
  not_found: "It is gone: another device changed it. Start again.",
};

/** Why connecting stopped. */
export function connectRefusal(error: unknown): string {
  if (error instanceof ApiError && error.code === "sign_in_failed") {
    const refusal = (error.body as { refusal?: unknown } | null)?.refusal;
    return signInText(typeof refusal === "string" ? refusal : "");
  }
  return refusalText(error, { ...SIGN_IN, ...REFUSED });
}

/** What the address opens: the guide, the test of an account, what to send an admin, or nothing of these. */
export type Connecting =
  | { view: "guide"; connection: Connection | null; warning: string; codesRefused: boolean }
  | { view: "test"; connection: Connection; warning: string; justNow: boolean }
  | { view: "blocked"; connection: Connection };

export function connectingOf(
  search: ConnectSearch,
  connections: readonly Connection[],
): Connecting | null {
  const id = search.connected ?? search.connection ?? search.open;
  const connection = connections.find((each) => each.id === id);
  if (!connection)
    return search.open === NEW_GOOGLE
      ? { view: "guide", connection: null, warning: "", codesRefused: false }
      : null;
  const { problem } = connection;
  const refusal = search.connected === undefined ? search.sign_in : undefined;
  if ((refusal ?? problem) === "refused_by_organization") return { view: "blocked", connection };
  const warning = refusal ? signInText(refusal) : "";
  const codesRefused = (refusal ?? problem) === "client_refused";
  if (problem === "not_signed_in" || codesRefused) {
    // Those a lost vault no longer has weren't refused
    const lost = connection.secrets.some((each) => each.kind === "oauth_client" && isWaiting(each));
    const why = warning || (codesRefused ? signInText("client_refused") : "");
    return { view: "guide", connection, warning: codesRefused && lost ? "" : why, codesRefused };
  }
  const justNow = search.connected !== undefined;
  if (justNow || refusal || problem) return { view: "test", connection, warning, justNow };
  return null;
}

/** The same in Settings, where an account that was read before opens beside the list, with Reconnect. */
export function settingUp(
  search: ConnectSearch,
  connections: readonly Connection[],
): Connecting | null {
  const connecting = connectingOf(search, connections);
  if (!connecting?.connection || !isConnected(connecting.connection)) return connecting;
  const ownPage =
    search.connected !== undefined ||
    search.sign_in === "client_refused" ||
    search.sign_in === "refused_by_organization";
  return ownPage ? connecting : null;
}
