// The timeline's state: the address's view and filters, scale and item open, what the API laid out, and the keys, which go
// through the projects and their items as they are shown, then through what has no time yet.

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useMemo } from "react";

import type { ViewAddress } from "@/routes/views/filter";
import { useView } from "@/routes/views/use-view";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { useShortcut } from "@/shell/shortcut-registry";
import { itemsQuery } from "../data";
import { timelineQuery } from "./data";
import { grouped } from "./layout";
import { parseSearch, type TimelineSearch } from "./search";

export function useTimeline(search: TimelineSearch) {
  const format = useFormat();
  const navigate = useNavigate();
  const go = (next: TimelineSearch, replace = false) => {
    void navigate({ to: "/projects/timeline", search: parseSearch({ ...next }), replace });
  };
  const view = useView(search, (next: ViewAddress) => {
    go({ ...next, scale: search.scale });
  });
  const here: TimelineSearch = { ...view.address, scale: search.scale, open: search.open };
  const now = useNow();
  const today = format.dayKey(now);
  const query = useQuery({
    ...timelineQuery(view.filter, today),
    enabled: !view.loading,
    placeholderData: keepPreviousData,
  });
  // The names of the projects and goals to choose from, as the list has them
  const { data: items } = useQuery(itemsQuery(view.filter.status === "dropped"));
  const found = useMemo(
    () => (query.data ? grouped(query.data, format, now) : null),
    [query.data, format, now],
  );
  const open = (id: string, replace = false) => {
    go({ ...here, open: id }, replace);
  };
  const order = found?.order ?? [];
  // On a computer something is always open: what is under way or comes next, until another is chosen
  const rows = found?.groups.flatMap((group) => group.rows) ?? [];
  const first = rows.find((item) => item.status !== "done") ?? rows[0] ?? order[0];
  const shown = search.open ?? first?.id;
  const move = (step: number) => {
    const at = order.findIndex((item) => item.id === shown);
    const next = order[at + step];
    if (!next) return;
    open(next.id, true);
    const row = document.querySelector<HTMLElement>(`[data-row="${CSS.escape(next.id)}"]`);
    row?.focus();
    row?.scrollIntoView({ block: "nearest" });
  };
  useShortcut("next", () => {
    move(1);
  });
  useShortcut("previous", () => {
    move(-1);
  });
  useShortcut("open", () => {
    if (shown) void navigate({ to: "/projects/$itemId", params: { itemId: shown } });
  });
  return {
    query,
    found,
    items,
    view,
    address: here,
    now,
    shown,
    open,
    close: () => {
      go({ ...here, open: undefined });
    },
    rescale: (scale: TimelineSearch["scale"]) => {
      go({ ...here, scale }, true);
    },
  };
}

export type ShownTimeline = ReturnType<typeof useTimeline>;
