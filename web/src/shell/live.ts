// Live data (tech §1.16): one stream per open app, `GET /api/events`. Each change names the tables it wrote; the app
// refetches the queries that read one of them, as each declares in `meta.tables` (liveQuery). After a gap, it refetches
// everything: when the server says `reset` (its log no longer reaches back to where the app was), and when the app
// opens a new stream itself after the old one stopped. The first stream tells only what comes after it opened, so what
// the screens read before is refetched then. A stream refused (signed out) sends the app to sign in.

import {
  notifyManager,
  type QueryClient,
  queryOptions,
  type QueryKey,
} from "@tanstack/react-query";

import { type Told, toldOf } from "@/lib/told";
import { updatingEnded } from "@/lib/updating";

declare module "@tanstack/react-query" {
  interface Register {
    queryMeta: {
      /** The tables the query reads: a change to one of them refetches it. `*`: any change. */
      tables?: readonly string[];
    };
  }
}

export const EVENTS_URL = "/api/events";
// After the stream stopped, before a new one
const RECONNECT_MS = 5000;

/** A query that follows the data live: it reads `tables`, and is refetched when one changes. */
export function liveQuery<T, K extends QueryKey>(options: {
  queryKey: K;
  queryFn: () => Promise<T>;
  tables: readonly string[];
}) {
  return queryOptions({
    queryKey: options.queryKey,
    queryFn: options.queryFn,
    meta: { tables: options.tables },
  });
}

/**
 * Read these again, and wait until the screens have what came. A query's promise is done before its components are told,
 * a turn later: what a press shows in the meantime, dropped right then, would show the old data for a moment.
 */
export async function readAgain(client: QueryClient, ...keys: QueryKey[]): Promise<void> {
  await Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey })));
  // In the same line as what tells the components, so after them
  await new Promise<void>((told) => {
    notifyManager.schedule(told);
  });
}

function refetchChanged(client: QueryClient, changed: readonly string[]) {
  void client.invalidateQueries({
    predicate: (query) => {
      const tables = query.meta?.tables ?? [];
      return tables.includes("*") || tables.some((table) => changed.includes(table));
    },
  });
}

export interface LiveOptions {
  /** The stream was refused: the app checks whether it is still signed in. */
  onRefused: () => void;
  /** A notification to show here, as the app is in front on this device. */
  onNotice?: ((told: Told) => void) | undefined;
}

/** Open the stream and keep it open; returns what closes it. */
export function connectLive(client: QueryClient, { onRefused, onNotice }: LiveOptions): () => void {
  let source: EventSource | undefined;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;

  const open = (afterGap: boolean) => {
    const stream = new EventSource(EVENTS_URL);
    source = stream;
    stream.addEventListener("ready", () => {
      updatingEnded();
      void client.invalidateQueries({
        predicate: ({ meta }) => afterGap || meta?.tables !== undefined,
      });
    });
    stream.addEventListener("reset", () => {
      updatingEnded();
      void client.invalidateQueries();
    });
    stream.addEventListener("changed", (event) => {
      const { tables } = JSON.parse((event as MessageEvent<string>).data) as { tables: string[] };
      refetchChanged(client, tables);
    });
    stream.addEventListener("notice", (event) => {
      const told = toldOf((event as MessageEvent<string>).data);
      if (told) onNotice?.(told);
    });
    stream.addEventListener("error", () => {
      // The browser reconnects by itself, with the last id, unless the server refused the stream
      if (stream.readyState !== EventSource.CLOSED || stopped) return;
      onRefused();
      retry = setTimeout(() => {
        open(true);
      }, RECONNECT_MS);
    });
  };

  open(false);
  return () => {
    stopped = true;
    clearTimeout(retry);
    source?.close();
  };
}
