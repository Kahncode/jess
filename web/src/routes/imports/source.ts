// The name of where an export comes from, guessed from its file.

// What an export is called around the name of where it comes from: "notion-export-2026-12-28.zip"
const NOISE = /\b(exports?|backups?|dump|archive|data|full|all)\b|\d+/gi;

/** Where it may come from, by its name: "Notion"; empty when the name doesn't say. */
export function guessedFrom(name: string): string {
  const said = name
    .replace(/(\.[a-z]\w{0,4}){1,2}$/i, "")
    .replace(/[-_.()[\]]+/g, " ")
    .replace(NOISE, " ")
    .replace(/\s+/g, " ")
    .trim();
  return said.charAt(0).toUpperCase() + said.slice(1);
}
