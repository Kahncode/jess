// What you change in a skill or a script, and what you say to a change that waits. The page an answer brings shows at
// once, before the live stream says it changed.

import { useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { type Call, useWrite, type Written } from "@/shell/undo-context";
import {
  type Learned,
  type ScriptPage,
  scriptQuery,
  type SkillPage,
  skillQuery,
  type SkillText,
  titleOf,
} from "./data";

export interface CodeText {
  code: string;
  tests: string;
}

type Shown = Written & { value: SkillPage | ScriptPage };

function useSending() {
  const write = useWrite();
  const queryClient = useQueryClient();
  /** The lists, the changes that wait and the other pages are read again. */
  const readRest = (but?: readonly unknown[]) => {
    void queryClient.invalidateQueries({
      queryKey: ["library"],
      predicate: ({ queryKey }) => queryKey[1] !== but?.[1] || queryKey[2] !== but?.[2],
    });
  };
  const send = async <T extends Shown>(
    key: readonly unknown[],
    call: Call<T>,
    said: (page: T["value"]) => string,
  ) => {
    const { value } = await write(call, (written) => said(written.value));
    queryClient.setQueryData(key, value);
    readRest(key);
  };
  return { write, send, readRest };
}

const kept = (title: string, page: SkillPage | ScriptPage) =>
  page.edit ? `Kept your change to ${title}. It isn't in use` : `Changed ${title}`;

function useSkillWrites(name: string) {
  const { send } = useSending();
  const key = skillQuery(name).queryKey;
  const params = { path: { name } };
  const title = titleOf(name);
  return {
    save: (text: SkillText, version: string) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/skills/{name}", { params, body: { ...text, version }, ...init }),
        (page) => kept(title, page),
      ),
    goBack: (id: string) =>
      send(
        key,
        (init) =>
          api.POST("/api/library/skills/{name}/go-back", { params, body: { id }, ...init }),
        () => `Went back to an earlier version of ${title}`,
      ),
    pin: (pinned: boolean) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/skills/{name}/pinned", { params, body: { pinned }, ...init }),
        () => `${pinned ? "Pinned" : "Unpinned"} ${title}`,
      ),
    lock: (locked: boolean) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/skills/{name}/locked", { params, body: { locked }, ...init }),
        () => `${locked ? "Locked" : "Unlocked"} ${title}`,
      ),
    limit: (space_id: string | null) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/skills/{name}/space", { params, body: { space_id }, ...init }),
        () => limited(title, space_id),
      ),
  };
}

const limited = (title: string, space: string | null) =>
  space === null ? `${title} is for every space now` : `${title} is for one space now`;

function useScriptWrites(name: string) {
  const { send } = useSending();
  const key = scriptQuery(name).queryKey;
  const params = { path: { name } };
  const title = titleOf(name);
  return {
    /** Answers once the checks ran. */
    save: (text: CodeText, version: string) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/scripts/{name}", { params, body: { ...text, version }, ...init }),
        (page) => kept(title, page),
      ),
    goBack: (id: string, version: string) =>
      send(
        key,
        (init) =>
          api.POST("/api/library/scripts/{name}/go-back", {
            params,
            body: { id, version },
            ...init,
          }),
        () => `Went back to an earlier version of ${title}`,
      ),
    pin: (pinned: boolean) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/scripts/{name}/pinned", { params, body: { pinned }, ...init }),
        () => `${pinned ? "Pinned" : "Unpinned"} ${title}`,
      ),
    lock: (locked: boolean) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/scripts/{name}/locked", { params, body: { locked }, ...init }),
        () => `${locked ? "Locked" : "Unlocked"} ${title}`,
      ),
    limit: (space_id: string | null) =>
      send(
        key,
        (init) =>
          api.PUT("/api/library/scripts/{name}/space", { params, body: { space_id }, ...init }),
        () => limited(title, space_id),
      ),
  };
}

/** The writes on one page. */
export function useLearnedWrites(kind: Learned, name: string) {
  const skill = useSkillWrites(name);
  const script = useScriptWrites(name);
  return { skill, script, decide: kind === "skill" ? skill : script };
}

export function useDraftWrites() {
  const { write, readRest } = useSending();
  return {
    /** `text`: a skill's as you edited it first. Answers once its checks ran. */
    use: async (id: string, title: string, text?: SkillText) => {
      await write(
        (init) =>
          api.POST("/api/library/drafts/{draft_id}/use", {
            params: { path: { draft_id: id } },
            body: text ? { text } : null,
            ...init,
          }),
        () => `Changed ${title}`,
      );
      readRest();
    },
    drop: async (id: string, title: string) => {
      await write(
        (init) =>
          api.POST("/api/library/drafts/{draft_id}/drop", {
            params: { path: { draft_id: id } },
            ...init,
          }),
        () => `Dropped the change to ${title}`,
      );
      readRest();
    },
  };
}
