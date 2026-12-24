// Projects' state: the address's view and filters, the space shown, the list they find, the item open, and the keys:
// next and previous open the rows in turn, done finishes the open one, open shows its whole page.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useFormat } from "@/shell/format";
import { useShortcut } from "@/shell/shortcut-registry";
import { ALL_SPACES, chooseSpace, useSpace } from "@/shell/space";
import { arrange, endOfMonth, isGoal, isProject, type Item, itemsQuery } from "./data";
import type { RowActions } from "./list";
import { type FilterName, parseSearch, type ProjectsSearch, type ViewId } from "./search";
import { type Finish, useFinish } from "./use-finish";

/** Write a new address: the space shown goes with it, so the address can be shared. */
function useSetSearch(space: string | null) {
  const navigate = useNavigate();
  return useCallback(
    (next: ProjectsSearch, replace = false) => {
      const search = parseSearch({ ...next, space: next.space ?? space ?? undefined });
      void navigate({ to: "/projects", search, replace });
    },
    [navigate, space],
  );
}

/** `j`, `k`, `d` and Enter on the rows. */
function useKeys(order: Item[], shown: Item | undefined, actions: RowActions) {
  const move = (step: number) => {
    const next = order[(shown ? order.indexOf(shown) : -1) + step];
    if (!next) return;
    actions.onOpen(next.id, true);
    const row = document.querySelector<HTMLElement>(`[data-row="${next.id}"]`);
    (row?.querySelector<HTMLElement>(".p-name") ?? row)?.focus();
    row?.scrollIntoView({ block: "nearest" });
  };
  useShortcut("next", () => {
    move(1);
  });
  useShortcut("previous", () => {
    move(-1);
  });
  useShortcut("done", () => {
    if (shown && !isProject(shown) && !isGoal(shown)) actions.onToggle(shown);
  });
  useShortcut("open", () => {
    if (shown) actions.onOpenPage(shown.id);
  });
}

/** What a row does, the same object while the list shows, so rows that didn't change aren't drawn again. */
function useRowActions(
  search: ProjectsSearch,
  setSearch: ReturnType<typeof useSetSearch>,
  finish: Finish,
) {
  const navigate = useNavigate();
  // Ticked while shown: they stay where they are until the list is left
  const [kept, setKept] = useState<ReadonlySet<string>>(new Set());
  // A repeating one ticked: its time, drawn done until the next takes its place
  const [ticking, setTicking] = useState<ReadonlyMap<string, string>>(new Map());
  const latest = useRef({ search, setSearch, finish, navigate });
  useEffect(() => {
    latest.current = { search, setSearch, finish, navigate };
  });
  const actions = useMemo<RowActions>(
    () => ({
      onOpen: (id, replace = false) => {
        const now = latest.current;
        now.setSearch({ ...now.search, open: id }, replace);
      },
      onOpenPage: (id) => {
        void latest.current.navigate({ to: "/projects/$itemId", params: { itemId: id } });
      },
      onToggle: (item) => {
        setKept((was) => new Set(was).add(item.id));
        const current = item.status === "done" ? undefined : item.occurrence?.id;
        if (current) setTicking((was) => new Map(was).set(item.id, current));
        void latest.current.finish
          .toggle(item, () => {
            latest.current.setSearch({ ...latest.current.search, open: item.id });
          })
          .then((went) => {
            if (!went && current) setTicking((was) => without(was, [item.id]));
          });
      },
    }),
    [],
  );
  return { actions, kept, ticking, setTicking };
}

function without<T>(map: ReadonlyMap<string, T>, ids: string[]): ReadonlyMap<string, T> {
  const left = new Map(map);
  for (const id of ids) left.delete(id);
  return left;
}

/** The repeating rows ticked whose time is still the one ticked; the others are forgotten. */
function useTicked(
  items: Item[],
  ticking: ReadonlyMap<string, string>,
  setTicking: (change: (was: ReadonlyMap<string, string>) => ReadonlyMap<string, string>) => void,
): ReadonlySet<string> {
  const ticked = useMemo(
    () =>
      new Set(
        items.filter((i) => i.occurrence && ticking.get(i.id) === i.occurrence.id).map((i) => i.id),
      ),
    [items, ticking],
  );
  useEffect(() => {
    const gone = [...ticking.keys()].filter((id) => !ticked.has(id));
    if (gone.length) setTicking((was) => without(was, gone));
  }, [ticked, ticking, setTicking]);
  return ticked;
}

/** Changing the view and the filters: each is a new address. */
function useFilters(search: ProjectsSearch, setSearch: ReturnType<typeof useSetSearch>) {
  const navigate = useNavigate();
  const filter = (name: FilterName, value: string | undefined) => {
    if (name !== "space") {
      setSearch({ ...search, open: undefined, [name]: value });
      return;
    }
    // The space switcher's choice, on this device too
    chooseSpace(value ?? ALL_SPACES);
    void navigate({
      to: "/projects",
      search: parseSearch({ ...search, open: undefined, space: value }),
    });
  };
  const setView = (view: ViewId) => {
    setSearch({ ...search, open: undefined, view: view === "all" ? undefined : view });
  };
  const clear = () => {
    chooseSpace(ALL_SPACES);
    void navigate({ to: "/projects", search: {} });
  };
  const back = () => {
    setSearch({ ...search, open: undefined });
  };
  return { filter, setView, clear, back };
}

export function useProjects(search: ProjectsSearch) {
  const format = useFormat();
  const device = useSpace();
  const space = search.space ?? device;
  const setSearch = useSetSearch(space);
  const query = useQuery(itemsQuery(search.status === "dropped"));
  const items = useMemo(() => query.data ?? [], [query.data]);
  const finish = useFinish();
  const { actions, kept, ticking, setTicking } = useRowActions(search, setSearch, finish);
  const ticked = useTicked(items, ticking, setTicking);
  const monthEnd = endOfMonth(format.dayKey(new Date()));
  const arranged = useMemo(
    () => arrange(items, { search, space, monthEnd, kept }),
    [items, search, space, monthEnd, kept],
  );
  const opened = items.find((item) => item.id === search.open);
  // On a computer something is always open: the first row, until another is chosen
  const shown = opened ?? arranged.order[0];
  useKeys(arranged.order, shown, actions);
  return {
    query,
    items,
    space,
    arranged,
    opened,
    shown,
    actions,
    ticked,
    finish,
    ...useFilters(search, setSearch),
  };
}

export type Projects = ReturnType<typeof useProjects>;
