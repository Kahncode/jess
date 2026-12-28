// How you write, as the API gives it (features §14, D145): the page with its parts, the interview about it, and the
// words of where a part holds.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Connection } from "@/routes/connect/data";
import { liveQuery } from "@/shell/live";

export type Writing = Schemas["WritingView"];
export type Part = Schemas["PartView"];
export type NewPart = Schemas["NewPart"];
export type Interview = Schemas["InterviewView"];
export type Channel = Schemas["Channel"];

/** Its page in Settings. */
export const HOW_YOU_WRITE = "how-you-write";

// How often to look again while your emails are read: no change says that it ended
const WHILE_READING_MS = 3000;

export const writingQuery = liveQuery({
  queryKey: ["writing"],
  queryFn: async () => dataOf(await api.GET("/api/writing")),
  tables: ["writing_pages"],
});

export const interviewQuery = {
  ...liveQuery({
    queryKey: ["writing", "interview"],
    queryFn: async () => dataOf(await api.GET("/api/writing/interview")),
    tables: ["writing_interviews", "chats", "decisions"],
  }),
  refetchInterval: ({ state }: { state: { data?: Interview | null | undefined } }) =>
    state.data?.state === "reading" ? WHILE_READING_MS : false,
};

export const soFarQuery = liveQuery({
  queryKey: ["writing", "so-far"],
  queryFn: async () => dataOf(await api.GET("/api/writing/interview/so-far")),
  tables: ["writing_questions", "writing_pages", "chats", "decisions"],
});

export const CHANNELS: Record<Channel, string> = {
  email: "Email",
  whatsapp: "WhatsApp",
  linkedin: "LinkedIn",
  slack: "Slack",
  phone: "Text messages",
};

/** An account as a part names it: "Work account", with its address when there are several of its kind. */
export function accountWords(account: Connection, accounts: readonly Connection[]): string {
  const kind = `${account.kind.charAt(0).toUpperCase()}${account.kind.slice(1)} account`;
  const alone = accounts.filter((each) => each.kind === account.kind).length === 1;
  return alone ? kind : `${kind}, ${account.name}`;
}

const several = (count: number, one: string, more: string) =>
  count ? `${String(count)} ${count === 1 ? one : more} you named` : "";

/** Where a part holds and for whom, less what its name says already. */
export function whereOf(part: Part, accounts: readonly Connection[]): string {
  const account = accounts.find(({ id }) => id === part.connection_id);
  const name = part.name.toLowerCase();
  return [
    account ? accountWords(account, accounts) : part.channel ? CHANNELS[part.channel] : "",
    part.audience,
    several(part.people.length, "person", "people"),
    several(part.companies.length, "company", "companies"),
  ]
    .filter((words) => words && !name.includes(words.toLowerCase()))
    .join(", ");
}

/** A text's length as the API counts it: characters, not the halves some are kept in. */
export const lengthOf = (text: string) => Array.from(text).length;

/** What to take out of a text to save it, or nothing. */
export function overText(text: string, cap: number): string {
  const over = lengthOf(text) - cap;
  return over > 0 ? `Take out ${String(over)} ${over === 1 ? "character" : "characters"}.` : "";
}

/** What is typed to add a part; `where`: a channel, or an account by its id. */
export interface Typed {
  name: string;
  where: string;
  audience: string;
  text: string;
}
export const NOTHING_TYPED: Typed = { name: "", where: "", audience: "", text: "" };

export const isTyped = (typed: Typed) =>
  Object.values(typed).some((value: string) => value.trim() !== "");
