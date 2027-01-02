// Every write Projects makes, through the undo line (useWrite): each shows what it did, with Undo. The lists and the
// page follow the live stream; they are also refetched at once after a write of this tab.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, ApiError, type Schemas } from "@/api/client";
import { type Call, useWrite, type Written } from "@/shell/undo-context";
import type { Choice } from "./places";
import type { ItemHours } from "./when/data";
import { listed } from "./when/words";

export type NewItem = Schemas["NewItem"];
export type Changes = Schemas["ItemChanges"];
export type Wait = Schemas["Wait"];

type Send = <T extends Written>(call: Call<T>, said?: (written: T) => string) => Promise<T>;

const path = (id: string) => ({ params: { path: { item_id: id } } });

/** Finishing was refused: this many items under it are still open. */
export function openItems(error: unknown): number | null {
  if (!(error instanceof ApiError) || error.code !== "open_items") return null;
  const open = (error.body as { open?: unknown } | null)?.open;
  return typeof open === "number" ? open : null;
}

/** What makes and changes items: creating, the fields, the notes, the place. */
function contentWrites(send: Send) {
  return {
    create: (body: NewItem) => send((init) => api.POST("/api/items", { body, ...init })),
    change: (id: string, body: Changes, said?: () => string) =>
      send((init) => api.PATCH("/api/items/{item_id}", { ...path(id), body, ...init }), said),
    /** Refused with `body_changed`, and both versions, when the notes changed since `base`. */
    saveBody: (id: string, body: string, base: string | null) =>
      send((init) =>
        api.PUT("/api/items/{item_id}/body", {
          ...path(id),
          body: { body, base_revision_id: base },
          ...init,
        }),
      ),
    parent: (id: string, parentId: string | null) =>
      send((init) =>
        api.PUT("/api/items/{item_id}/parent", {
          ...path(id),
          body: { parent_id: parentId },
          ...init,
        }),
      ),
    /** Where it happens, by the name shown; none when it is removed. */
    place: (id: string, choice: Choice, name: string) =>
      send(
        (init) =>
          "place_id" in choice
            ? api.PATCH("/api/items/{item_id}", { ...path(id), body: choice, ...init })
            : api.PUT("/api/items/{item_id}/place", { ...path(id), body: choice, ...init }),
        () => (name ? `Where: ${name}` : "Removed the place"),
      ),
    /** When it can happen: its own windows, days and weekly limit, and the other side's opening hours. */
    hours: (id: string, body: ItemHours) =>
      send(
        (init) => api.PUT("/api/items/{item_id}/hours", { ...path(id), body, ...init }),
        () => "Saved. It counts from your next replan",
      ),
    /** Who it is with, by their names in the same order, and whether it waits for a time to reach them. */
    people: (id: string, body: Schemas["People"], names: readonly string[]) =>
      send(
        (init) => api.PUT("/api/items/{item_id}/people", { ...path(id), body, ...init }),
        () => `With ${listed(names) || "nobody"}. It counts from your next replan`,
      ),
    /** Planned whenever you can, whether or not they can be reached. */
    planAnyway: (id: string) =>
      send(
        (init) =>
          api.PATCH("/api/items/{item_id}", {
            ...path(id),
            body: { reach_people: false },
            ...init,
          }),
        () => "I plan it whether or not they can be reached. It counts from your next replan",
      ),
    space: (id: string, spaceId: string) =>
      send((init) =>
        api.PUT("/api/items/{item_id}/space", {
          ...path(id),
          body: { space_id: spaceId },
          ...init,
        }),
      ),
  };
}

/** What blocks what. */
function blockWrites(send: Send) {
  return {
    /** Refused with `blocks_loop`, and the `chain` it would close, when they would wait for each other. */
    block: (from: string, to: string) =>
      send((init) =>
        api.POST("/api/links", {
          body: { kind: "blocks", from_item_id: from, to_item_id: to },
          ...init,
        }),
      ),
    unblock: (linkId: string) =>
      send((init) =>
        api.DELETE("/api/links/{link_id}", { params: { path: { link_id: linkId } }, ...init }),
      ),
  };
}

/** Labels on and off, and comments in the log. */
function labelWrites(send: Send) {
  return {
    label: (id: string, label: { label_id?: string; name?: string }) =>
      send((init) =>
        api.POST("/api/items/{item_id}/labels", { ...path(id), body: label, ...init }),
      ),
    unlabel: (id: string, labelId: string) =>
      send((init) =>
        api.DELETE("/api/items/{item_id}/labels/{label_id}", {
          params: { path: { item_id: id, label_id: labelId } },
          ...init,
        }),
      ),
    comment: (id: string, text: string) =>
      send((init) =>
        api.POST("/api/items/{item_id}/log", {
          ...path(id),
          body: { kind: "comment", text },
          ...init,
        }),
      ),
  };
}

/** Where an item is in its life: done, reopened, dropped and back, set aside, waiting. */
function lifeWrites(send: Send) {
  return {
    /** Refused with `open_items` while items under it are open, unless `dropOpen`. */
    complete: (id: string, dropOpen = false, said?: () => string) =>
      send(
        (init) =>
          api.POST("/api/items/{item_id}/complete", {
            ...path(id),
            body: { drop_open: dropOpen },
            ...init,
          }),
        said,
      ),
    /** Back to not started: from done, waiting or set aside. */
    reopen: (id: string) =>
      send((init) =>
        api.PATCH("/api/items/{item_id}", {
          ...path(id),
          body: { status: "not_started" },
          ...init,
        }),
      ),
    drop: (id: string) =>
      send((init) => api.POST("/api/items/{item_id}/drop", { ...path(id), ...init })),
    bringBack: (id: string) =>
      send((init) => api.POST("/api/items/{item_id}/bring-back", { ...path(id), ...init })),
    setAside: (id: string) =>
      send((init) => api.POST("/api/items/{item_id}/set-aside", { ...path(id), ...init })),
    /** It may be brought up again as something you never get to: "Leave it alone", taken back. */
    bringUpAgain: (id: string) =>
      send((init) => api.POST("/api/items/{item_id}/bring-up-again", { ...path(id), ...init })),
    wait: (id: string, body: Wait, said?: () => string) =>
      send((init) => api.POST("/api/items/{item_id}/wait", { ...path(id), body, ...init }), said),
  };
}

export function useItemWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const send: Send = async (call, said) => {
      const done = await write(call, said);
      void queryClient.invalidateQueries({ queryKey: ["items"] });
      void queryClient.invalidateQueries({ queryKey: ["item"] });
      void queryClient.invalidateQueries({ queryKey: ["labels"] });
      void queryClient.invalidateQueries({ queryKey: ["can-happen"] });
      void queryClient.invalidateQueries({ queryKey: ["rules"] });
      return done;
    };
    return {
      ...contentWrites(send),
      ...blockWrites(send),
      ...labelWrites(send),
      ...lifeWrites(send),
    };
  }, [write, queryClient]);
}

export type ItemWrites = ReturnType<typeof useItemWrites>;
