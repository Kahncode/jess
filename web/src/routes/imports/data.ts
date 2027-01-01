// What you bring from elsewhere (features §4b), live: the imports of a chat, their files, their parts, and what is in one.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Import = Schemas["ImportView"];
export type ImportFile = Schemas["FileView"];
export type ImportPart = Schemas["ImportPartView"];
export type PartDetail = Schemas["ImportPartDetail"];
export type PartThing = PartDetail["things"][number];
export type PartQuestion = PartDetail["questions"][number];

export const importsQuery = (chatId: string) =>
  liveQuery({
    queryKey: ["imports", chatId],
    queryFn: async () =>
      dataOf(await api.GET("/api/imports", { params: { query: { chat_id: chatId } } })),
    tables: ["imports"],
  });

const of = (importId: string) => ({ params: { path: { import_id: importId } } });

export const importQuery = (importId: string) =>
  liveQuery({
    queryKey: ["import", importId],
    queryFn: async () => dataOf(await api.GET("/api/imports/{import_id}", of(importId))),
    tables: ["imports"],
  });

/** Its files, and how much of each is there. */
export const importFilesQuery = (importId: string) =>
  liveQuery({
    queryKey: ["import-files", importId],
    queryFn: async () => dataOf(await api.GET("/api/imports/{import_id}/files", of(importId))),
    tables: ["imports"],
  });

export const importPartsQuery = (importId: string) =>
  liveQuery({
    queryKey: ["import-parts", importId],
    queryFn: async () => dataOf(await api.GET("/api/imports/{import_id}/parts", of(importId))),
    tables: ["imports", "import_parts"],
  });

/** One part, with its things and questions: what you skip and answer, and its undo, change it. */
export const importPartQuery = (partId: string) =>
  liveQuery({
    queryKey: ["import-part", partId],
    queryFn: async () => {
      const params = { path: { part_id: partId } };
      return dataOf(await api.GET("/api/imports/parts/{part_id}", { params }));
    },
    tables: ["imports", "import_things", "import_questions"],
  });

/** Asked, and not answered: its card is in the Inbox. */
export const waitsForYou = ({ state, answer }: ImportPart) => state === "asked" && answer === null;
/** Still to come, whatever it waits for; not one of a kind Jess can't bring over yet. */
export const isToCome = ({ state, not_yet }: ImportPart) => state !== "asked" && !not_yet;

/** Those whose parts are shown: what is under way, else the last one gone through. */
export function shownBeside(imports: readonly Import[]): Import[] {
  const gone = imports.filter(({ going }) => going !== null && going !== "stopped");
  const under = gone.filter(({ going }) => going !== "done");
  return under.length ? under : gone.slice(0, 1);
}
