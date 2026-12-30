// The people you know, as the API gives them (features §16c, D146; docs/as-built/people.md): who they are, where and
// when each can be reached, when you were in touch, and the words of that.

import { infiniteQueryOptions, useQuery } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import { deviceTimeZone, type Formatter } from "@/lib/format";
import { spokenDay, spokenWhen } from "@/routes/inbox/time-words";
import { liveQuery } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";

export type Person = Schemas["PersonView"];
export type Address = Schemas["AddressView"];
export type Contact = Schemas["ContactView"];

const PAGE = 50;

/** Everyone, by name. Two people may have the same one. */
export const peopleQuery = liveQuery({
  queryKey: ["people"],
  queryFn: async () => dataOf(await api.GET("/api/people")),
  tables: [
    "people",
    "organisations",
    "contact_addresses",
    "contacts_made",
    "keep_in_touch",
    "opening_hours",
    "time_ranges",
    "brain_pages",
  ],
});

/** Your time zone, once your settings are read. */
export function useYourZone(): string | undefined {
  const { data: settings } = useQuery(settingsQuery);
  return settings && (settings.home_time_zone ?? settings.time_zone ?? deviceTimeZone());
}

/** When you were in touch, the newest first, a page at a time. */
export const historyQuery = (id: string) =>
  infiniteQueryOptions({
    queryKey: ["people", "history", id],
    queryFn: async ({ pageParam: before }) => {
      const params = { path: { person_id: id }, query: { limit: PAGE, ...(before && { before }) } };
      return dataOf(await api.GET("/api/people/{person_id}/history", { params }));
    },
    initialPageParam: "",
    getNextPageParam: ({ contacts }) => (contacts.length < PAGE ? undefined : contacts.at(-1)?.at),
    meta: { tables: ["contact_addresses", "contacts_made"] },
  });

/** Each time once: an email to two of their addresses is one. */
export function onceEach(contacts: readonly Contact[]): Contact[] {
  const keyOf = ({ connection_id, email_id, event_id, id }: Contact) =>
    email_id || event_id ? [connection_id, email_id, event_id].join("/") : id;
  return [...new Map(contacts.map((each) => [keyOf(each), each])).values()];
}

/** How you were in touch: "Marta wrote to you", then `Email "Thursday", today 08:52`; an older one by its day alone. */
export function contactWords(format: Formatter, name: string, contact: Contact) {
  const { channel, direction, title, at } = contact;
  const met = channel === "meeting";
  const when = format.day(at) === "Today" ? spokenWhen(format, at) : spokenDay(format, at);
  const what = met ? title : title ? `Email "${title}"` : "Email";
  return {
    main: met ? "You met" : direction === "sent" ? `You wrote to ${name}` : `${name} wrote to you`,
    note: [what, when].filter(Boolean).join(", "),
  };
}

/** "Every 6 weeks", "Every 10 days". */
export function everyWords(days: number): string {
  const [count, unit] = days % 7 === 0 ? [days / 7, "week"] : [days, "day"];
  return count === 1 ? `Every ${unit}` : `Every ${String(count)} ${unit}s`;
}
