// The view open in the list or the week: the filter its address says, or the kept view it names, and going to another.
// The space follows the device's, unless the address or the view says one.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";

import { chooseSpace, ALL_SPACES, useSpace } from "@/shell/space";
import { viewsQuery } from "./data";
import {
  addressOf,
  EVERY_SPACE,
  type Filter,
  type FilterName,
  filtersOf,
  fromApi,
  isSame,
  isSet,
  type KeptView,
  type ViewAddress,
} from "./filter";

/** `go` opens another address of the same screen. */
export function useView(address: ViewAddress, go: (next: ViewAddress) => void) {
  const device = useSpace();
  const navigate = useNavigate();
  const { data: views } = useQuery(viewsQuery);
  const kept = views?.find((view) => view.id === address.view);
  const said = filtersOf(address);
  const changed = kept !== undefined && isSet(said);
  const filter: Filter =
    kept && !changed
      ? fromApi(kept.filter)
      : filtersOf({
          ...said,
          space: said.space === EVERY_SPACE ? undefined : (said.space ?? device ?? undefined),
        });

  // A kept view's space is its own: the app's views open in the device's
  const presetSpace = kept ? (device ?? undefined) : filter.space;

  const show = (next: Filter, on = device) => {
    if (!kept) go(addressOf(next, on));
    else if (isSame(next, fromApi(kept.filter))) go({ view: kept.id });
    else go({ view: kept.id, ...filtersOf(next), space: next.space ?? EVERY_SPACE });
  };
  return {
    filter,
    kept,
    views: views ?? [],
    /** The kept view open has other filters than those kept. */
    changed,
    /** The address names a view that was deleted. */
    gone: address.view !== undefined && views !== undefined && !kept,
    /** What it names isn't read yet. */
    loading: address.view !== undefined && views === undefined,
    called: kept ? undefined : address.called,
    asked: kept ? undefined : address.asked,
    /** This address with its space, so that it says the same on another device. */
    address: kept || address.space || !filter.space ? address : { ...address, space: filter.space },
    set: (name: FilterName, value: string | undefined) => {
      // The space switcher's choice, on this device too, but for a view that has its own
      const chosen = name === "space" && !kept;
      if (chosen) chooseSpace(value ?? ALL_SPACES);
      show({ ...filter, [name]: value }, chosen ? (value ?? null) : device);
    },
    /** The space the app's own views open in, and are counted in. */
    presetSpace,
    /** One that comes with the app. */
    openPreset: (preset: Filter) => {
      go(addressOf({ ...preset, space: presetSpace }, device));
    },
    openKept: (view: KeptView) => {
      const to = view.kind === "week" ? "/week" : "/projects";
      void navigate({ to, search: { view: view.id } });
    },
    /** What was changed is kept in it now. */
    settle: () => {
      if (kept) go({ view: kept.id });
    },
    /** The kept view open was deleted: the device's space stays. */
    leave: () => {
      go({});
    },
    clear: () => {
      chooseSpace(ALL_SPACES);
      go({});
    },
  };
}

export type View = ReturnType<typeof useView>;
