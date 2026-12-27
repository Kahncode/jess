// What you change in the brain. The page an answer brings shows at once, before the live stream says it changed.

import { useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/api/client";
import { useWrite } from "@/shell/undo-context";
import { brainQuery, type Page, pageQuery } from "./data";

export function useBrainWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  const show = (page: Page) => {
    queryClient.setQueryData(pageQuery(page.path).queryKey, page);
    // The page's history, those that link to it, and the tree
    void queryClient.invalidateQueries({
      queryKey: ["brain"],
      predicate: ({ queryKey }) => queryKey[2] !== page.path || queryKey[1] !== "page",
    });
    return page;
  };
  return {
    confirm: async (path: string, text: string) =>
      show(
        (
          await write((init) =>
            api.POST("/api/brain/page/facts/confirm", { body: { path, text }, ...init }),
          )
        ).value,
      ),
    forget: async (path: string, text: string) =>
      show(
        (
          await write((init) =>
            api.POST("/api/brain/page/facts/forget", { body: { path, text }, ...init }),
          )
        ).value,
      ),
    /** `base`: the version it started from. Throws `page_changed` when another was saved since. */
    save: async (path: string, text: string, base: string | null) =>
      show(
        (
          await write((init) =>
            api.PUT("/api/brain/page", { body: { path, text, base_version: base }, ...init }),
          )
        ).value,
      ),
    create: async (body: Schemas["CreatePage"]) => {
      const page = show(
        (await write((init) => api.POST("/api/brain/pages", { body, ...init }))).value,
      );
      await queryClient.invalidateQueries({ queryKey: brainQuery.queryKey });
      return page;
    },
  };
}
