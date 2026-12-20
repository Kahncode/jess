// Activity's state: the filters, the entries they find, the one open, and moving through them with the keys.

import { useInfiniteQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";

import { activityQuery, type Entry, type Who } from "@/routes/activity/data";
import { useShortcut } from "@/shell/shortcut-registry";
import { showAllSpaces, useSpace } from "@/shell/space";

/** Show `entry` in the pane: a new place in the history, or this one again when moving with the keys. */
function useShow() {
  const navigate = useNavigate();
  return (entry: Entry | null, replace = false) => {
    void navigate({ to: "/activity", search: entry ? { open: entry.id } : {}, replace });
  };
}

/** `j` and `k` open the next and previous entries, and take the focus to their rows. */
function useMoving(entries: Entry[], shown: Entry | undefined, show: ReturnType<typeof useShow>) {
  const move = (step: number) => {
    const next = entries[(shown ? entries.indexOf(shown) : -1) + step];
    if (!next) return;
    show(next, true);
    const row = document.querySelector<HTMLElement>(`[data-entry="${next.id}"]`);
    row?.focus();
    row?.scrollIntoView({ block: "nearest" });
  };
  useShortcut("next", () => {
    move(1);
  });
  useShortcut("previous", () => {
    move(-1);
  });
}

/** `open`: the entry of the address, if any. */
export function useActivity(open: string | undefined) {
  const space = useSpace();
  const [who, setWho] = useState<Who>("jess");
  const [failed, setFailed] = useState(false);
  const [search, setSearch] = useState("");
  const deferred = useDeferredValue(search.trim());
  const query = useInfiniteQuery(activityQuery({ who, space, failed, search: deferred }));
  const entries = query.data?.pages.flatMap((page) => page.entries) ?? [];
  const opened = entries.find((entry) => entry.id === open);
  // On a computer something is always open: the newest entry, until another is chosen
  const shown = opened ?? entries[0];
  const show = useShow();

  useMoving(entries, shown, show);
  const clear = () => {
    setWho("jess");
    setFailed(false);
    setSearch("");
    showAllSpaces();
  };
  const filtered = who !== "jess" || failed || !!search || space !== null;
  return {
    who,
    setWho,
    failed,
    setFailed,
    search,
    setSearch,
    filtered,
    clear,
    query,
    entries,
    opened,
    shown,
    show,
  };
}
