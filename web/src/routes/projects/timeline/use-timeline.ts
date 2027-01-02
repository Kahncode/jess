// The timeline's state: the address's filters, scale and item open, what the API laid out, and the keys, which go
// through the projects and their items as they are shown, then through what has no time yet.

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useMemo } from "react";

import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { useShortcut } from "@/shell/shortcut-registry";
import { ALL_SPACES, chooseSpace, useSpace } from "@/shell/space";
import { itemsQuery } from "../data";
import type { FilterName } from "../search";
import { timelineQuery } from "./data";
import { grouped } from "./layout";
import { parseSearch, type TimelineSearch } from "./search";

export function useTimeline(search: TimelineSearch) {
  const format = useFormat();
  const navigate = useNavigate();
  const device = useSpace();
  const space = search.space ?? device;
  const now = useNow();
  const today = format.dayKey(now);
  const query = useQuery({
    ...timelineQuery(space, search.project, today),
    placeholderData: keepPreviousData,
  });
  // The names of the projects to choose from, as the list has them
  const { data: items = [] } = useQuery(itemsQuery(false));
  const found = useMemo(
    () => (query.data ? grouped(query.data, format, now) : null),
    [query.data, format, now],
  );
  const go = (next: TimelineSearch, replace = false) => {
    void navigate({
      to: "/projects/timeline",
      search: parseSearch({ ...next, space: next.space ?? space ?? undefined }),
      replace,
    });
  };
  const open = (id: string, replace = false) => {
    go({ ...search, open: id }, replace);
  };
  const filter = (name: FilterName, value: string | undefined) => {
    if (name === "space") chooseSpace(value ?? ALL_SPACES);
    const next = parseSearch({
      ...search,
      space: space ?? undefined,
      open: undefined,
      [name]: value,
    });
    void navigate({ to: "/projects/timeline", search: next });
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
    space,
    now,
    shown,
    open,
    filter,
    close: () => {
      go({ ...search, open: undefined });
    },
    rescale: (scale: TimelineSearch["scale"]) => {
      go({ ...search, scale }, true);
    },
  };
}

export type ShownTimeline = ReturnType<typeof useTimeline>;
