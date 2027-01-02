// A page of the Brain (jess-brain.js): its text, its facts with how Jess knows each, what it links to and its changes;
// or its file as it is. Core facts also says how full it is.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { ApiError } from "@/api/client";
import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { Markdown, MarkdownLine } from "@/components/markdown";
import { PageLinks } from "@/components/page-links";
import { Segmented } from "@/components/segmented";
import { Line, Lines } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { historyQuery, type Page, pageQuery } from "./data";
import { Editing, Gone } from "./editing";
import { Facts } from "./facts";
import { PersonOfPage } from "./person";
import { readable, splitDay } from "./text";
import { type PageDraft, usePageDraft } from "./use-draft";
import { WhichIsRight } from "./which";
import { dateWord, folderOf, kindLine } from "./words";

type Open = (path: string) => void;

/** What it links to, and what links to it. */
function Linked({ page, onOpen }: { page: Page; onOpen: Open }) {
  const there = new Map(page.linked_from.map((each) => [each.path, each.name]));
  for (const { name, path } of page.links)
    if (path !== null && path !== page.path) there.set(path, name.split("/").at(-1) ?? name);
  const missing = page.links.filter(({ path }) => path === null);
  if (!there.size && !missing.length && page.kind !== "core") return null;
  return (
    <div className="group linked" role="group" aria-label="Linked">
      <span className="label">Linked</span>
      {page.kind === "core" && (
        <Link className="list-row" to="/settings/$page" params={{ page: "how-to-work-with-me" }}>
          <span>
            How to work with me
            <br />
            <span className="small muted">Always in mind</span>
          </span>
        </Link>
      )}
      {[...there].map(([path, name]) => (
        <button
          key={path}
          type="button"
          className="list-row"
          onClick={() => {
            onOpen(path);
          }}
        >
          <span>
            {name}
            <br />
            <span className="small muted">{folderOf({ path, name, kind: "note" })}</span>
          </span>
        </button>
      ))}
      {missing.map(({ name }) => (
        <p key={name} className="none">
          {name}
          <br />
          <span className="small muted">No page yet</span>
        </p>
      ))}
    </div>
  );
}

function Changes({ path }: { path: string }) {
  const format = useFormat();
  const { data: changes, error } = useQuery(historyQuery(path));
  return (
    <section className="sec" aria-label="History">
      <h2>History</h2>
      {error && !changes && <p className="muted">I couldn&apos;t read its history.</p>}
      {changes?.length === 0 && <p className="muted">Nothing changed yet.</p>}
      <Lines>
        {changes?.map(({ id, at, summary }) => (
          <Line key={id} main={summary} note={format.when(at)} />
        ))}
      </Lines>
    </section>
  );
}

/** How full the core facts are, of the most they can hold. */
function Fullness({ text, cap }: { text: string; cap: number }) {
  // As the API counts them: characters, not the halves some are kept in
  const percent = Math.min(100, Math.round((Array.from(text).length / cap) * 100));
  const words = `${String(percent)}% full`;
  return (
    <div className="sec read">
      <div
        className="meter"
        role="meter"
        aria-label="How full it is"
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuetext={words}
      >
        <i style={{ width: `${String(percent)}%` }} />
      </div>
      <span className="small muted">
        {words}. Half a page is the most it can hold. When it is full, I merge and drop what is old.
      </span>
    </div>
  );
}

function Before({ page }: { page: Page }) {
  const format = useFormat();
  if (!page.history.length) return null;
  return (
    <section className="sec" aria-label="Before">
      <h2>Before</h2>
      <Lines>
        {page.history.map((entry, i) => {
          const { said, on } = splitDay(entry);
          return (
            <Line key={i} main={<MarkdownLine text={said} />} note={on && dateWord(format, on)} />
          );
        })}
      </Lines>
    </section>
  );
}

function Read({ page }: { page: Page }) {
  const text = readable(page.text);
  const empty = !text && !page.facts.length && !page.history.length;
  return (
    <div className="page">
      {text && <Markdown page text={text} />}
      {empty && <p className="muted">Nothing is written here yet.</p>}
      {page.kind === "person" && <PersonOfPage path={page.path} />}
      <Facts page={page} />
      <Before page={page} />
      {page.cap !== null && <Fullness text={page.text} cap={page.cap} />}
    </div>
  );
}

function Head({
  page,
  face,
  onFace,
  onEdit,
  history,
  onHistory,
}: {
  page: Page;
  face: string;
  onFace: (face: string) => void;
  onEdit: () => void;
  history: boolean;
  onHistory: () => void;
}) {
  const format = useFormat();
  const { data: changes } = useQuery(historyQuery(page.path));
  return (
    <div className="page-head">
      <div>
        <p className="small muted">{folderOf(page)}</p>
        <h1>{page.name}</h1>
        <p className="small muted">{kindLine(format, page, changes?.[0]?.at)}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {page.kind !== "core" && (
          <Segmented
            label="Show"
            segments={[
              { id: "page", label: "Page" },
              { id: "file", label: "File" },
            ]}
            value={face}
            onChange={onFace}
          />
        )}
        <Button action="edit" onClick={onEdit}>
          Edit
        </Button>
        <Button action="history" aria-expanded={history} onClick={onHistory}>
          History
        </Button>
      </div>
    </div>
  );
}

function Shown({ page, onEdit, onOpen }: { page: Page; onEdit: () => void; onOpen: Open }) {
  const [face, setFace] = useState("page");
  const [history, setHistory] = useState(false);
  return (
    <>
      <Head
        page={page}
        face={face}
        onFace={setFace}
        onEdit={onEdit}
        history={history}
        onHistory={() => {
          setHistory(!history);
        }}
      />
      <div className="aside">
        <div className="page">
          <WhichIsRight page={page} />
          {history && <Changes path={page.path} />}
          {face === "file" ? <Command>{page.text}</Command> : <Read page={page} />}
        </div>
        <div className="page beside">
          <Linked page={page} onOpen={onOpen} />
          <p className="small muted">
            Something wrong? Change it here, or{" "}
            <Link className="link" to="/chats" search={{ open: "new", page: page.path }}>
              tell me
            </Link>
            .
          </p>
        </div>
      </div>
    </>
  );
}

function Missing({
  error,
  draft,
  path,
  onOpen,
}: {
  error: Error;
  draft: PageDraft;
  path: string;
  onOpen: Open;
}) {
  const gone = error instanceof ApiError && error.status === 404;
  // Deleted while you were writing: yours is still here
  if (gone && draft.value) return <Gone path={path} draft={draft} onMade={onOpen} />;
  return (
    <p className="muted">
      {gone
        ? "I can't find this page. It may have been renamed or deleted."
        : "I couldn't read this page."}
    </p>
  );
}

/** The page open, or being written: what you typed there stays on this device until it is saved or left. */
export function PagePane({ path, onOpen }: { path: string; onOpen: Open }) {
  const { data: page, error } = useQuery(pageQuery(path));
  const draft = usePageDraft(path);
  const gone = error instanceof ApiError && error.status === 404;
  if (error && (gone || !page))
    return <Missing error={error} draft={draft} path={path} onOpen={onOpen} />;
  if (!page) return null;
  const links = new Map(page.links.map((link) => [link.name, link.path]));
  return (
    <PageLinks value={links}>
      {draft.value ? (
        <Editing page={page} draft={draft} />
      ) : (
        <Shown
          page={page}
          onOpen={onOpen}
          onEdit={() => {
            draft.start(page);
          }}
        />
      )}
    </PageLinks>
  );
}
