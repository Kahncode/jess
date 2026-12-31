// Automations' state: the list, the filters, the one open, what opens under its buttons, and moving with the keys.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { useShortcut } from "@/shell/shortcut-registry";
import { showAllSpaces, useSpace } from "@/shell/space";
import { type Automation, automationsQuery, filtered, idOf, type Kind, NEW_ROUTINE } from "./data";

/** What opens under the open one's buttons: pausing it, or moving its next time. */
export type Opening = "pausing" | "moving" | null;

/** Show one in the pane: a new place in the history, or this one again when moving with the keys. */
function useShow() {
  const navigate = useNavigate();
  return (automation: Automation | null, replace = false) => {
    void navigate({
      to: "/automations",
      search: automation ? { open: idOf(automation) } : {},
      replace,
    });
  };
}

/** `j` and `k` open the next and previous ones, in the list's order, and take the focus to their rows. */
function useMoving(
  shown: Automation[],
  open: Automation | undefined,
  show: ReturnType<typeof useShow>,
) {
  const move = (step: number) => {
    const next = shown[(open ? shown.indexOf(open) : -1) + step];
    if (!next) return;
    show(next, true);
    const row = document.querySelector<HTMLElement>(`[data-automation="${idOf(next)}"]`);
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

/** `open`: the one of the address, if any. */
export function useAutomations(open: string | undefined) {
  const space = useSpace();
  const [kind, setKind] = useState<Kind | null>(null);
  const [opening, setOpening] = useState<Opening>(null);
  const query = useQuery(automationsQuery);
  const all = query.data ?? [];
  const shown = filtered(all, { space, kind });
  // One being written in stays open while the list changes around it: by the filters, or as something runs
  const [held, setHeld] = useState<{ id: string; at: string | undefined } | null>(null);
  const kept = held?.at === open ? all.find((automation) => idOf(automation) === held?.id) : null;
  const adding = open === NEW_ROUTINE;
  const opened = kept ?? shown.find((automation) => idOf(automation) === open);
  // On a computer one is always open: the first, until another is chosen
  const pane = adding ? undefined : (opened ?? shown[0]);
  const navigate = useShow();
  const show = (automation: Automation | null, replace = false) => {
    setOpening(null);
    navigate(automation, replace);
  };

  /** Keep this one open, or let the list decide again. */
  const hold = (id: string | null) => {
    setHeld(id === null ? null : { id, at: open });
  };

  useMoving(shown, pane, show);
  const clear = () => {
    setKind(null);
    showAllSpaces();
  };
  return {
    query,
    all,
    shown,
    opened,
    adding,
    hold,
    pane,
    show,
    kind,
    setKind,
    filtered: kind !== null || space !== null,
    clear,
    opening,
    setOpening,
  };
}

export type AutomationsState = ReturnType<typeof useAutomations>;
