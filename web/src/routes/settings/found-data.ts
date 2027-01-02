// What you asked to connect, and what I found of it (tech §5.2): read until it is found, and what each way in needs.

import { queryOptions } from "@tanstack/react-query";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import { CSRF_HEADER } from "@/lib/api";
import { noteAnswer } from "@/lib/updating";
import { liveQuery } from "@/shell/live";

export type FoundView = Schemas["FoundView"];
export type Found = Schemas["Found"];
export type Way = NonNullable<Schemas["Yes"]["way"]>;
export type ReadConfiguration = Schemas["ReadConfiguration"];

const LOOKING_MS = 3000;

export const foundQuery = (id: string) =>
  queryOptions({
    ...liveQuery({
      queryKey: ["found", id],
      queryFn: async () =>
        dataOf(await api.GET("/api/mcp/found/{found_id}", { params: { path: { found_id: id } } })),
      tables: ["found_connections"],
    }),
    // What looks is a run: one that is stopped writes nothing there
    refetchInterval: ({ state }) => (state.data?.state === "looking" ? LOOKING_MS : false),
  });

/** Where it is shown, and said yes to. */
export const foundAddress = (id: string) => `/settings/connections?found=${encodeURIComponent(id)}`;

/**
 * What another assistant takes, or part of it: it may hold keys, so it never goes where a name or an address goes. No
 * name, address or wish has a brace in it.
 */
export const isConfiguration = (text: string) => /[{}]/.test(text);

/** As a secret's value goes (lib/secure-field.ts): its bytes alone, sent once, and no answer says them back. */
export async function sendConfiguration(spaceId: string, text: string): Promise<ReadConfiguration> {
  const response = await fetch(`/api/mcp/configurations?space_id=${encodeURIComponent(spaceId)}`, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/octet-stream",
      [CSRF_HEADER]: "1",
    },
    body: new TextEncoder().encode(text),
  });
  const body: unknown = await response.json().catch(() => null);
  noteAnswer(response, body);
  if (!response.ok) {
    throw new ApiError(response.status, (body as { error?: string } | null)?.error ?? null, body);
  }
  return dataOf({ data: body as ReadConfiguration, response });
}

/** An address as a person says it: without its scheme, or the slash that ends it. */
export const bare = (address: string) => address.replace(/^https?:\/\//, "").replace(/\/$/, "");

/** The ways in that you can choose from, the best first. */
export const waysOf = ({ ways }: Found): Way[] => ways.filter((way): way is Way => way !== "local");

/** You sign in on its own site: nothing to type here. */
export const signsInThere = (way: Way | undefined) => way === "registration";

/** Something to look at before the yes. */
export const hasWarning = ({ gateway, new_domains, other_domains, unchecked_domains }: Found) =>
  gateway || new_domains.length + other_domains.length + unchecked_domains.length > 0;
