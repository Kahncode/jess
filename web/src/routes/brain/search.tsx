// What a search finds (jess-brain.js): the files as you type, and once you press Enter, Jess's answer with the files it
// was read from. Everything of a page is text here, never HTML.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { Fragment } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Markdown } from "@/components/markdown";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { written } from "@/lib/markers";
import { choicesQuery } from "@/routes/models/data";
import { plainPassage } from "@/lib/markdown";
import { useFormat } from "@/shell/format";
import type { Answer, PageName } from "./data";
import type { useSearch } from "./use-search";
import { filesWord, folderOf, howSure, notAnswered } from "./words";

type Search = ReturnType<typeof useSearch>;
type Open = (path: string) => void;

/** The words searched, bold where the text has them. */
function Found({ text, words }: { text: string; words: string }) {
  const wanted = words.match(/[\p{L}\p{N}]+/gu) ?? [];
  if (!wanted.length) return text;
  const each = new RegExp(`(?<![\\p{L}\\p{N}])(${wanted.join("|")})`, "giu");
  return text
    .split(each)
    .map((part, i) => (i % 2 ? <b key={i}>{part}</b> : <Fragment key={i}>{part}</Fragment>));
}

function Files({ files, search, onOpen }: { files: PageName[]; search: Search; onOpen: Open }) {
  const passages = new Map(search.files?.results.map(({ path, passage }) => [path, passage]));
  return (
    <section className="sec" aria-label="Files found">
      <div role="status">
        <h2>{files.length ? filesWord(files.length) : "No file has this"}</h2>
      </div>
      <div className="group linked">
        {files.map((file) => (
          <button
            key={file.path}
            type="button"
            className="list-row ic"
            onClick={() => {
              onOpen(file.path);
            }}
          >
            <Icon name="file" />
            <span>
              {file.name}
              <br />
              <span className="small muted">
                <Found text={plainPassage(passages.get(file.path) ?? "")} words={search.text} />
              </span>
            </span>
            <span className="small muted">{folderOf(file)}</span>
          </button>
        ))}
      </div>
    </section>
  );
}

/** Without a model for the search, files are found by their words alone: how to find more. */
function NoSearchModel() {
  const navigate = useNavigate();
  const { data: choices } = useQuery(choicesQuery);
  const job = choices?.roles.find(({ role }) => role === "embeddings");
  if (!job || job.own.length) return null;
  return (
    <div className="card mt-6">
      <p>
        These hold the exact words you typed. With a search model, I also find files that say it
        another way.
      </p>
      <div>
        <Button
          action="connect"
          onClick={() =>
            void navigate({ to: "/settings/$page", params: { page: "tools-and-models" } })
          }
        >
          Pick a model
        </Button>
      </div>
    </div>
  );
}

function Answered({ answer }: { answer: Answer }) {
  const format = useFormat();
  return (
    <div className="sec read gap-3">
      {answer.answer === null ? (
        <p>None of your files has it.</p>
      ) : (
        <>
          <Markdown className="answer" text={written(format, answer.answer)} />
          <p className="small muted">{howSure(answer)}</p>
        </>
      )}
      {answer.left_out && (
        <p className="small muted">
          I left out something someone else wrote in these files: it may give me orders, or I
          couldn&apos;t check it.
        </p>
      )}
    </div>
  );
}

export function SearchPane({ search, onOpen }: { search: Search; onOpen: Open }) {
  const { files, failed, asking, answer, refused } = search;
  const found = files?.results ?? [];
  if (!answer && !asking)
    return (
      <section>
        {refused && <Warning>{notAnswered(refused)}</Warning>}
        {failed && !files && <Warning>I couldn&apos;t search the files. Try again.</Warning>}
        <div className="sec">
          {files && <Files files={found} search={search} onOpen={onOpen} />}
          <p className="small muted">Press Enter to ask me instead.</p>
        </div>
        {files && <NoSearchModel />}
      </section>
    );
  // The files of an answer are those it was read from; without one, those that come near
  const read = answer?.answer ? answer.files : found;
  return (
    <section>
      <div className="aside">
        <div className="page">
          <div role="status">{answer && <Answered answer={answer} />}</div>
          {!answer && <Working words="Reading your files" />}
          {read.length > 0 && <Files files={read} search={search} onOpen={onOpen} />}
        </div>
        <p className="small muted">
          An answer names the files it was read from. If none has it, I say so.
        </p>
      </div>
    </section>
  );
}
