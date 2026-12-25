// Your windows and what changes them (features §7). Each change shows at once and is saved by itself, one after the
// other, so a second one never goes over what the first said.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type Window = Schemas["WindowView"];
export type NewWindow = Schemas["NewWindow"];

export const windowsQuery = liveQuery({
  queryKey: ["windows"],
  queryFn: async () => dataOf(await api.GET("/api/windows")),
  tables: ["windows", "time_ranges"],
});

const REFUSED = {
  window_name_taken: "You have a window of that name already.",
  window_in_use: "One of your rules uses this window. Change that rule first.",
  not_found: "This window was removed.",
};

/** What is on its way, by the window's id: null for one being removed. */
type Pending = Readonly<Record<string, Window | null>>;

function shownWith(windows: readonly Window[], pending: Pending): Window[] {
  return windows.flatMap((each) => {
    const waiting = pending[each.id];
    return waiting === undefined ? [each] : waiting ? [waiting] : [];
  });
}

export function useWindows() {
  const { data } = useQuery(windowsQuery);
  const queryClient = useQueryClient();
  const write = useWrite();
  const [pending, setPending] = useState<Pending>({});
  const [refused, setRefused] = useState("");
  const last = useRef<Promise<unknown>>(Promise.resolve());

  /** Send it after those before; `value` is what the window then is. */
  const save = useCallback(
    async (id: string, value: Window | null, send: () => Promise<unknown>) => {
      setRefused("");
      setPending((now) => ({ ...now, [id]: value }));
      const sent = last.current.then(send);
      last.current = sent.catch(() => undefined);
      try {
        await sent;
        await queryClient.cancelQueries({ queryKey: windowsQuery.queryKey });
        queryClient.setQueryData(
          windowsQuery.queryKey,
          (now) => now && shownWith(now, { [id]: value }),
        );
      } catch (error) {
        setRefused(refusalText(error, REFUSED));
      }
      // Unless it changed again meanwhile
      setPending((now) =>
        now[id] === value
          ? Object.fromEntries(Object.entries(now).filter(([key]) => key !== id))
          : now,
      );
      void queryClient.invalidateQueries({ queryKey: windowsQuery.queryKey });
    },
    [queryClient],
  );

  const change = (window: Window) => {
    const { id, ...body } = window;
    const path = { window_id: id };
    void save(id, window, () =>
      write((init) => api.PUT("/api/windows/{window_id}", { params: { path }, body, ...init })),
    );
  };
  const remove = (id: string) => {
    const path = { window_id: id };
    void save(id, null, () =>
      write((init) => api.DELETE("/api/windows/{window_id}", { params: { path }, ...init })),
    );
  };
  /** The window added; null when it was refused. */
  const add = async (body: NewWindow): Promise<Window | null> => {
    setRefused("");
    try {
      const { value } = await write((init) => api.POST("/api/windows", { body, ...init }));
      queryClient.setQueryData(windowsQuery.queryKey, (now) =>
        now && !now.some((each) => each.id === value.id) ? [...now, value] : now,
      );
      return value;
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
      return null;
    }
  };
  return { windows: data && shownWith(data, pending), refused, change, remove, add };
}

export type Windows = ReturnType<typeof useWindows>;
