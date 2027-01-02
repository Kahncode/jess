// What Jess learned to do (features §17, docs/as-built/skills.md and scripts.md): its skills and scripts, the changes to
// them that wait, and the services scripts may reach. The Brain, Settings and Automations read them here.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Skill = Schemas["SkillFound"];
export type SkillPage = Schemas["SkillPage"];
export type SkillText = Schemas["SkillText"];
export type Script = Schemas["ScriptListed"];
export type ScriptPage = Schemas["ScriptPage"];
export type Draft = Schemas["DraftView"];
export type SkillDraft = Schemas["SkillDraft"];
export type LastChange = Schemas["LastChange"];
export type OwnChange = Schemas["OwnChange"];
export type Service = Schemas["ServiceAllowed"];
export type Learned = Draft["kind"];

const SKILLS = ["skills", "skill_uses", "skill_checks"];
const SCRIPTS = ["library_files", "library_checks"];
const DRAFTS = ["library_drafts"];

export const skillsQuery = liveQuery({
  queryKey: ["library", "skills"],
  queryFn: async () => dataOf(await api.GET("/api/library/skills")),
  tables: SKILLS,
});

export const skillQuery = (name: string) =>
  liveQuery({
    queryKey: ["library", "skill", name],
    queryFn: async () =>
      dataOf(await api.GET("/api/library/skills/{name}", { params: { path: { name } } })),
    tables: [...SKILLS, "runs"],
  });

export const scriptsQuery = liveQuery({
  queryKey: ["library", "scripts"],
  queryFn: async () => dataOf(await api.GET("/api/library/scripts")),
  tables: SCRIPTS,
});

export const scriptQuery = (name: string) =>
  liveQuery({
    queryKey: ["library", "script", name],
    queryFn: async () =>
      dataOf(await api.GET("/api/library/scripts/{name}", { params: { path: { name } } })),
    // A service you allow, or a key you save, puts one in use; a skill or a rule may use it
    tables: [...SCRIPTS, "code_hosts", "secrets", "skills", "rules", "runs"],
  });

/** Oldest first. */
export const draftsQuery = liveQuery({
  queryKey: ["library", "drafts"],
  queryFn: async () => dataOf(await api.GET("/api/library/drafts")),
  tables: DRAFTS,
});

/** What a change to a skill would make different in its text. */
export const skillDraftQuery = (id: string) =>
  liveQuery({
    queryKey: ["library", "draft", id],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/library/drafts/{draft_id}/skill", {
          params: { path: { draft_id: id } },
        }),
      ),
    tables: [...DRAFTS, "skills"],
  });

export const servicesQuery = liveQuery({
  queryKey: ["library", "services"],
  queryFn: async () => dataOf(await api.GET("/api/library/services")),
  tables: ["code_hosts", "secrets", "library_files"],
});

/** Its page in the Brain, as `open` names it: "skills/write-a-quote". A page of the brain ends with `.md`. */
export const pageOf = (kind: Learned, name: string) =>
  `${kind === "skill" ? "skills" : "scripts"}/${name}`;

export function learnedOf(open: string): { kind: Learned; name: string } | null {
  const [, folder, name] = /^(skills|scripts)\/([a-z0-9][a-z0-9_-]*)$/.exec(open) ?? [];
  return name ? { kind: folder === "skills" ? "skill" : "script", name } : null;
}

/** "write-a-quote" and "invoice_check" as you read them: "Write a quote", "Invoice check". */
export function titleOf(name: string): string {
  const words = name.replace(/[-_]+/g, " ").trim();
  return words.slice(0, 1).toUpperCase() + words.slice(1);
}
