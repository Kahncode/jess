// What another app on Android shares with Jess (features §5, D113): the service worker takes the form the phone sends,
// and only ever queues it, as outside material. Any site can make a browser send such a form, so nothing here may do
// more: it answers nothing, approves nothing and opens no chat.

import { keep, keepFile, type KeptFile, MOST_FILE_BYTES, newId } from "@/lib/captures-kept";
import { isPicture, pictureType } from "@/lib/pictures";

/** The manifest's share target (vite.config.ts). */
export const SHARE_PATH = "/share";
/** Where the app opens then: `add` says what to show. */
export const SHARED_ADDRESS = "/today?add=shared";

const text = (form: FormData, name: string) => {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
};

/** Its title, text and address, one a line, each said once: apps put the address in the text too. */
function wordsOf(form: FormData): string {
  const lines: string[] = [];
  for (const part of [text(form, "title"), text(form, "text"), text(form, "url")])
    if (part && !lines.some((line) => line.includes(part))) lines.push(part);
  return lines.join("\n");
}

/** Queue what a share holds: its words as one capture, and each picture or file as one. */
export async function queueShare(form: FormData): Promise<void> {
  const words = wordsOf(form);
  if (words) await keep({ kind: "text", source: "shared", text: words, ...newId() });
  for (const file of form.getAll("files")) {
    if (typeof file === "string") continue;
    const { name, size } = file;
    const kept: KeptFile = { kind: "file", name, size, spaceId: null, ...newId() };
    if (size > MOST_FILE_BYTES) {
      // Nobody is there to tell: its line says why, with Delete, and what is in it is never read
      await keep({ ...kept, refused: "too_large" });
      continue;
    }
    const content = await file.arrayBuffer();
    const mediaType = pictureType(file);
    if (mediaType && isPicture(file))
      await keep({ kind: "picture", source: "shared", mediaType, content, ...newId() });
    else await keepFile(kept, content);
  }
}
