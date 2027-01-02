// What Jess has of what you added: those not sorted yet, one with what came of it, and the names the shortcuts offer.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { loadNames, saveNames } from "@/lib/offline";
import type { Names } from "@/lib/shortcuts";
import { isProject, itemsQuery, labelsQuery } from "@/routes/projects/data";
import { OPEN } from "@/routes/projects/statuses";
import { beginRead } from "@/shell/answers-context";
import { liveQuery } from "@/shell/live";

export type Capture = Schemas["CaptureView"];
/** `read`: which read this is, as the Inbox's (`InboxRead`): a card answered after it began may still be in it. */
export type Review = Schemas["ReviewView"] & { read: number };

/** The page of what came of one. */
export const addedAt = (id: string) => `/added/${encodeURIComponent(id)}`;

/** Not sorted yet, the newest first. */
export const capturesQuery = liveQuery({
  queryKey: ["captures"],
  queryFn: async () => dataOf(await api.GET("/api/captures")),
  tables: ["captures"],
});

export const reviewQuery = (id: string) =>
  liveQuery({
    queryKey: ["capture", id],
    queryFn: async (): Promise<Review> => {
      const read = beginRead();
      const params = { path: { capture_id: id } };
      return {
        ...dataOf(await api.GET("/api/captures/{capture_id}/review", { params })),
        read,
      };
    },
    tables: ["captures", "items", "item_labels", "decisions", "blocks"],
  });

const NONE: Names = { projects: [], labels: [] };

/** Your open projects and your labels: with no network, those seen last. */
export function useNames(): Names {
  const { data: items } = useQuery(itemsQuery(false));
  const { data: labels } = useQuery(labelsQuery);
  const [saved, setSaved] = useState(NONE);
  const names = useMemo<Names | null>(
    () =>
      items && labels
        ? {
            projects: items
              .filter((item) => isProject(item) && OPEN.includes(item.status))
              .map(({ id, title }) => ({ id, name: title })),
            labels: labels.map(({ id, name }) => ({ id, name })),
          }
        : null,
    [items, labels],
  );
  useEffect(() => {
    if (names) {
      void saveNames(names).catch(() => undefined);
      return;
    }
    let gone = false;
    void loadNames()
      .then((last) => {
        if (!gone && last) setSaved(last);
      })
      .catch(() => undefined);
    return () => {
      gone = true;
    };
  }, [names]);
  return names ?? saved;
}
