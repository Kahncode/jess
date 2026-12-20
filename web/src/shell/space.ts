// The space switcher (features §4, §19b): All, or one space, which filters every list. Kept per device, in
// localStorage, so each device keeps its own.

import { useQuery } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

import { spacesQuery } from "@/shell/queries";

const KEY = "jess-space";
export const ALL_SPACES = "all";
const listeners = new Set<() => void>();

function read(): string {
  try {
    return localStorage.getItem(KEY) ?? ALL_SPACES;
  } catch {
    return ALL_SPACES;
  }
}

export function chooseSpace(space: string) {
  try {
    localStorage.setItem(KEY, space);
  } catch {
    // Storage refused (private mode): the choice lasts until the page closes
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** The space chosen on this device, or null for all of them. A space since removed counts as all. */
/** Back to all spaces, as Clear filters does. */
export function showAllSpaces() {
  chooseSpace(ALL_SPACES);
}

export function useSpace(): string | null {
  const chosen = useSyncExternalStore(subscribe, read);
  const { data: spaces } = useQuery(spacesQuery);
  if (chosen === ALL_SPACES || (spaces && !spaces.some((space) => space.id === chosen)))
    return null;
  return chosen;
}
