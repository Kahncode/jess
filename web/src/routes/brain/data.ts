// The brain's pages, as the API gives them (docs/as-built/brain.md). A page is named by its path: "companies/Contoso.md".

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Page = Schemas["PageView"];
export type PageName = Schemas["PageName"];
export type Folder = Schemas["FolderView"];
export type Fact = Schemas["FactView"];
export type Conflict = Schemas["ConflictView"];
export type Answer = Schemas["AnswerView"];
export type Kind = Schemas["PageKind"];

const TABLES = ["brain_pages"];
// With the questions about its facts
const OF_A_PAGE = [...TABLES, "fact_conflicts"];

export const brainQuery = liveQuery({
  queryKey: ["brain", "tree"],
  queryFn: async () => dataOf(await api.GET("/api/brain")),
  tables: TABLES,
});

export const pageQuery = (path: string) =>
  liveQuery({
    queryKey: ["brain", "page", path],
    queryFn: async () => dataOf(await api.GET("/api/brain/page", { params: { query: { path } } })),
    tables: OF_A_PAGE,
  });

/** Its latest changes, the newest first. */
export const historyQuery = (path: string) =>
  liveQuery({
    queryKey: ["brain", "history", path],
    queryFn: async () =>
      dataOf(await api.GET("/api/brain/page/history", { params: { query: { path } } })),
    tables: TABLES,
  });

/** The files that hold what is typed: no chat model is called. */
export const searchQuery = (q: string) =>
  liveQuery({
    queryKey: ["brain", "search", q],
    queryFn: async () => dataOf(await api.GET("/api/brain/search", { params: { query: { q } } })),
    tables: TABLES,
  });

/** Ask for an answer: a call of a model, which costs money, so it is never a query, which may be read again. */
export const askBrain = async (q: string): Promise<Answer> =>
  dataOf(await api.GET("/api/brain/answer", { params: { query: { q } } }));
