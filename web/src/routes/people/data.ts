// A person you know, as the API gives them (features §16c, D146): who they are, when you were in touch, and the words
// of that. Their page in the Brain, when they have one, says the rest. And everyone, with where and when each can be
// reached (docs/as-built/people.md).

import { infiniteQueryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { deviceTimeZone, type Formatter } from "@/lib/format";
import { spokenWhen } from "@/routes/inbox/time-words";
import { liveQuery } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

export type Person = Schemas["PersonView"];
export type Address = Schemas["AddressView"];
export type Contact = Schemas["ContactView"];
export type Fact = Schemas["FactView"];

const PAGE = 50;

/** Everyone, by name. Two people may have the same one. */
export const peopleQuery = liveQuery({
  queryKey: ["people"],
  queryFn: async () => dataOf(await api.GET("/api/people")),
  tables: [
    "people",
    "organisations",
    "contact_addresses",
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

export const personQuery = (id: string) =>
  liveQuery({
    queryKey: ["people", "one", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/people/{person_id}", { params: { path: { person_id: id } } })),
    tables: ["people", "contact_addresses", "contacts_made", "keep_in_touch", "opening_hours"],
  });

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

/** Their page in the Brain. */
export const pageQuery = (path: string) =>
  liveQuery({
    queryKey: ["brain", "page", path],
    queryFn: async () => dataOf(await api.GET("/api/brain/page", { params: { query: { path } } })),
    tables: ["brain_pages"],
  });

/** Each time once: an email to two of their addresses is one. */
export function onceEach(contacts: readonly Contact[]): Contact[] {
  const keyOf = ({ connection_id, email_id, event_id, id }: Contact) =>
    email_id || event_id ? [connection_id, email_id, event_id].join("/") : id;
  return [...new Map(contacts.map((each) => [keyOf(each), each])).values()];
}

export const dateWord = (format: Formatter, on: string) => format.date(`${on}T12:00:00`);

/** How you were in touch: "Marta wrote to you", then `Email "Thursday", today 08:52`. */
export function contactWords(format: Formatter, name: string, contact: Contact) {
  const { channel, direction, title, at } = contact;
  const met = channel === "meeting";
  const what = met ? title : title ? `Email "${title}"` : "Email";
  return {
    main: met ? "You met" : direction === "sent" ? `You wrote to ${name}` : `${name} wrote to you`,
    note: [what, spokenWhen(format, at)].filter(Boolean).join(", "),
  };
}

const upper = (text: string) => text.slice(0, 1).toUpperCase() + text.slice(1);

/** Who says something nobody confirmed. */
export const saysSo = (source: string | null) => `${upper(source ?? "someone else")} says so`;

/** How Jess knows a fact: "You said so, 03/11/26". */
export function howKnown(format: Formatter, { confidence, source, on }: Fact): string {
  const said = {
    stated: "You said so",
    inferred: source ? `Worked out from ${source}` : "Worked out",
    claimed: saysSo(source),
  }[confidence];
  return on ? `${said}, ${dateWord(format, on)}` : said;
}

/** "Every 6 weeks", "Every 10 days". */
export function everyWords(days: number): string {
  const [count, unit] = days % 7 === 0 ? [days / 7, "week"] : [days, "day"];
  return count === 1 ? `Every ${unit}` : `Every ${String(count)} ${unit}s`;
}

/** What changes a person. Each throws the API's refusal. */
export function usePersonWrites(id: string) {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const again = () => queryClient.invalidateQueries({ queryKey: ["people"] });
    const address = (address_id: string) => ({ params: { path: { address_id } } });
    const showPage = ({ value }: { value: Schemas["PageView"] }) => {
      queryClient.setQueryData(pageQuery(value.path).queryKey, value);
    };
    return {
      keepInTouch: async (every_days: number | null) => {
        const params = { path: { person_id: id } };
        const { value } = await write((init) =>
          api.PUT("/api/people/{person_id}/keep-in-touch", {
            params,
            body: { every_days },
            ...init,
          }),
        );
        queryClient.setQueryData(personQuery(id).queryKey, value);
      },
      confirmAddress: async (of: string) => {
        await write((init) =>
          api.POST("/api/addresses/{address_id}/confirm", { ...address(of), ...init }),
        );
        await again();
      },
      deleteAddress: async (of: string) => {
        await write((init) =>
          api.DELETE("/api/addresses/{address_id}", { ...address(of), ...init }),
        );
        await again();
      },
      confirmFact: async (path: string, text: string) => {
        const body = { path, text };
        showPage(
          await write((init) => api.POST("/api/brain/page/facts/confirm", { body, ...init })),
        );
      },
      deleteFact: async (path: string, text: string) => {
        const body = { path, text };
        showPage(
          await write((init) => api.POST("/api/brain/page/facts/forget", { body, ...init })),
        );
      },
    };
  }, [write, queryClient, id]);
}

export type PersonWrites = ReturnType<typeof usePersonWrites>;
