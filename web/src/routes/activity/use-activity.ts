// Activity's state: the filters, the entries they find, the one open, and moving through them with the keys.

import { useInfiniteQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useDeferredValue, useState } from "react";

import { activityQuery, type Entry, type Who } from "@/routes/activity/data";
import { useShortcut } from "@/shell/shortcut-registry";
import { showAllSpaces, useSpace } from "@/shell/space";

/** What the address says: the entry open, and the key of the other agent of yours whose entries alone are shown. */
export interface ActivitySearch {
  open?: string;
  agent?: string;
}

/** Show `entry` in the pane: a new place in the history, or this one again when moving with the keys. */
function useShow(agent: string | undefined) {
  const navigate = useNavigate();
  return (entry: Entry | null, replace = false) => {
    void navigate({
      to: "/activity",
      search: { ...(entry && { open: entry.id }), ...(agent && { agent }) },
      replace,
    });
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

/** Whose entries are shown: the filter's, or one agent's as the address says, until another filter is pressed. */
function useWho(agent: string | undefined) {
  const navigate = useNavigate();
  const [chosen, setChosen] = useState<Who>("jess");
  const setWho = (who: Who) => {
    setChosen(who);
    if (agent) void navigate({ to: "/activity", search: {} });
  };
  return { who: agent ? "agents" : chosen, setWho } as const;
}

export function useActivity({ open, agent }: ActivitySearch) {
  const space = useSpace();
  const { who, setWho } = useWho(agent);
  const [failed, setFailed] = useState(false);
  const [search, setSearch] = useState("");
  const deferred = useDeferredValue(search.trim());
  const query = useInfiniteQuery(
    activityQuery({ who, agent: agent ?? null, space, failed, search: deferred }),
  );
  const entries = query.data?.pages.flatMap((page) => page.entries) ?? [];
  const opened = entries.find((entry) => entry.id === open);
  // On a computer something is always open: the newest entry, until another is chosen
  const shown = opened ?? entries[0];
  const show = useShow(agent);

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
    agent,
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
