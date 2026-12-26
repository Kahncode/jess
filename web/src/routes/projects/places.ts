// Where an item happens (features §3): what there is to choose from as you type, and its words. A contact's and Google's
// names and addresses are someone else's words: shown as text. A contact's is stored once picked; of Google's, only the
// place's ID and what you typed, so what it is called is asked again each time it is shown (D103).

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { liveQuery } from "@/shell/live";

export type Place = Schemas["PlaceView"];
export type Suggested = Schemas["SuggestedPlace"];
type Body = Schemas["TypedPlace"] | Schemas["HomePlace"] | Schemas["ContactPlace"];
/** One to store, or, with `place_id`, one of yours; `place_id` null removes it. */
export type Choice = Body | Schemas["GooglePlace"] | { place_id: string | null };

const PAUSE_MS = 300;

const named = (name: string, address: string) =>
  !address || address.toLowerCase().startsWith(name.toLowerCase())
    ? address || name
    : `${name}, ${address}`;

/** As Jess keeps it: for a place from Google Maps, the words you typed. */
export function placeText({ source, name, address }: Place): string {
  if (source === "home") return "Home";
  return name ? named(name, address) : address;
}

/** What Google Maps calls a place of its own, by its id in Jess. Null when it can't say, or `id` is null. */
export function useGoogleText(id: string | null): string | null {
  const { data } = useQuery({
    queryKey: ["place-now", id],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/places/{place_id}/now", { params: { path: { place_id: id ?? "" } } }),
      ),
    enabled: id !== null,
    // Never kept longer than it is shown
    gcTime: 0,
    retry: false,
  });
  return data ? named(data.name, data.address) : null;
}

export const suggestedText = ({ name, address }: Suggested) => named(name, address);

/** "Car repair. 1.4 km from home". */
export function suggestedNote(format: Formatter, found: Suggested): string {
  const far = found.meters_from_home;
  return [found.kind, far === null ? null : `${format.distance(far)} from home`]
    .filter(Boolean)
    .join(". ");
}

/** What is typed, once you pause: the server is asked for a word, not for each letter. */
export function usePaused(typed: string): string {
  const [paused, setPaused] = useState(typed);
  useEffect(() => {
    const timer = setTimeout(() => {
      setPaused(typed);
    }, PAUSE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [typed]);
  return paused;
}

/** `lookup`: one for each time the choice is opened, as Google bills what is typed until one is picked together. */
export function usePlaces(value: string, lookup: string) {
  const typed = value.trim();
  const q = usePaused(typed);
  const yours = useQuery({
    ...liveQuery({
      queryKey: ["places", "yours", q],
      queryFn: async () => dataOf(await api.GET("/api/places", { params: { query: { q } } })),
      tables: ["places", "settings"],
    }),
    placeholderData: keepPreviousData,
  });
  // Asked with nothing typed too, which has the accounts ready to be searched
  const contacts = useQuery({
    queryKey: ["places", "contacts", q],
    queryFn: async () =>
      dataOf(await api.GET("/api/places/contacts", { params: { query: { q } } })),
    placeholderData: keepPreviousData,
    gcTime: 0,
    retry: false,
  });
  const maps = useQuery({
    queryKey: ["places", "found", q, lookup],
    queryFn: async () =>
      dataOf(await api.GET("/api/places/found", { params: { query: { q, lookup } } })),
    placeholderData: keepPreviousData,
    gcTime: 0,
    retry: false,
  });
  return {
    typed,
    yours: yours.data,
    contacts: q ? (contacts.data?.found ?? []) : [],
    contactsUnread: contacts.isError || contacts.data?.unread === true,
    found: q && !maps.isError ? (maps.data?.found ?? []) : [],
    /** Undefined until it answered once. */
    maps: maps.isError ? ("no_answer" as const) : maps.data?.state,
    /** What is shown is for what is typed now. */
    settled: q === typed && !maps.isFetching,
  };
}
