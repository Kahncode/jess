// The Brain's words (docs/brand/voice.md; jess-brain.js).

import { ApiError } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { plainText } from "@/lib/markdown";
import type { Answer, Fact, Folder, Kind, PageName } from "./data";

const FOLDERS: Record<string, string> = {
  people: "People",
  companies: "Companies",
  projects: "Projects",
  notes: "Notes",
};
export const KINDS: Record<Kind, string> = {
  note: "Note",
  person: "Person",
  company: "Company",
  project: "Project",
  core: "Core facts",
};

export const CORE_ABOUT =
  "I read this in every conversation, so I keep it short. You can change any of it";

/** "People"; a folder you made yourself keeps its name. */
export const folderWord = ({ path }: Pick<Folder, "path">): string =>
  path === "" ? "At the top" : (FOLDERS[path] ?? path);

export const folderOf = ({ path, kind }: PageName): string =>
  kind === "core" ? "Always in mind" : folderWord({ path: path.split("/").slice(0, -1).join("/") });

const upper = (text: string) => text.slice(0, 1).toUpperCase() + text.slice(1);

/** "Company, updated yesterday". */
export function kindLine(format: Formatter, { kind }: PageName, updated: string | undefined) {
  if (kind === "core") return CORE_ABOUT;
  if (!updated) return KINDS[kind];
  const day = format.day(updated);
  const said = day === "Today" || day === "Yesterday" ? day.toLowerCase() : day;
  return `${KINDS[kind]}, updated ${said}`;
}

/** A date without a time: taken at noon, so it is the same day in any zone. */
export const dateWord = (format: Formatter, on: string) => format.date(`${on}T12:00:00`);

/** "You said so, 03/11/26"; without the day when nobody noted it. */
export const saidOn = (format: Formatter, said: string, on: string | null | undefined) =>
  on ? `${said}, ${dateWord(format, on)}` : said;

/** How Jess knows a fact: "You said so, 03/11/26". */
export function howKnown(format: Formatter, { confidence, source, on }: Fact): string {
  const said = {
    stated: "You said so",
    inferred: source ? `Worked out from ${source}` : "Worked out",
    claimed: `${upper(source ?? "someone else")} says so`,
  }[confidence];
  return saidOn(format, said, on);
}

/** How sure an answer is, from the weakest fact it rests on. Yours only when every one of them is. */
export function howSure({ confidence, source }: Answer): string {
  if (confidence === "claimed")
    return `${upper(source ?? "someone else")} says so. You haven't confirmed it.`;
  if (confidence === "inferred")
    return `I worked it out${source ? ` from ${source}` : ""}. You haven't confirmed it.`;
  if (confidence === "stated") return "You said so.";
  return "I can't tell how sure this is. Check the files it came from.";
}

export const filesWord = (count: number) => `${String(count)} ${count === 1 ? "file" : "files"}`;

/** A line of a page without its marks, for a row: `[[people/Marta|her]]` is "her". */
export const lineWords = (text: string) =>
  plainText(
    text.replace(
      /\[\[([^[\]|\n]+)(?:\|([^[\]\n]*))?\]\]/g,
      (_, name: string, as?: string) => as ?? name,
    ),
  );

const NOT_ANSWERED: Record<string, string> = {
  over_limit: "This would go over your spending limit, so I haven't answered.",
  no_model: "I have no model to answer with yet. Pick one in Settings, Tools and models.",
  no_model_key: "I have no key for the models. Enter it in Settings, Tools and models.",
  model_gone: "My model is no longer offered. Pick another in Settings, Tools and models.",
  no_credit: "Your OpenRouter account has no credit left, so I can't answer.",
};

export function notAnswered(error: unknown): string {
  const code = error instanceof ApiError ? error.code : null;
  return NOT_ANSWERED[code ?? ""] ?? "I couldn't answer. Press Enter to try again.";
}

const REFUSED: Record<string, string> = {
  page_exists: "There is a page with this name already. Give this one another.",
  page_path:
    "I can't use this name. Leave out / \\ : * ? \" < > | [ ] # ^ and a dot at either end.",
  updating: "I'm updating, so nothing can be saved until I'm back. What you wrote is kept here.",
  brain_unavailable: "I can't reach the brain's files. What you wrote is kept here: try again.",
};

/** Why a page wasn't saved; what you typed is still there. */
export function notSaved(error: unknown): string {
  const failed = "I couldn't save this. What you wrote is kept here: try again.";
  if (!(error instanceof ApiError)) return failed;
  if (error.code === "too_long") {
    const { length, cap } = error.body as { length: number; cap: number };
    const over = length - cap;
    return `This is ${String(over)} ${over === 1 ? "character" : "characters"} too long, so nothing was saved. Take that out, and save again.`;
  }
  return REFUSED[error.code ?? ""] ?? failed;
}
