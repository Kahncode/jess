// A source open (features §5b; jess-brain.js, A page): its text with the passage asked for marked, what came of it, and
// its file to download or delete. A thread's text stays in the mailbox: its excerpts, and the way to Gmail.

import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { ActionIcon } from "@/components/icon";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { pageAt } from "@/routes/inbox/mail-data";
import { fileAt, isGone, partOf, sourceQuery, type SourceText } from "@/routes/sources/data";
import { PassagesText } from "@/routes/sources/text";
import { useSourceWrites } from "@/routes/sources/use-source";
import { doingWords, failureOf, UNREADABLE } from "@/routes/sources/words";
import { addedAt } from "@/shell/adding/queries";
import { useFormat } from "@/shell/format";

const KINDS: Record<SourceText["kind"], string> = {
  document: "Document",
  photo: "Picture",
  recording: "Recording",
  thread: "Emails",
  meeting: "Notes of a meeting",
};

type Writes = ReturnType<typeof useSourceWrites>;

export function Download({ id, name }: { id: string; name: string }) {
  return (
    <a className="btn" href={fileAt(id)} download aria-label={`Download ${name}`}>
      <ActionIcon action="download" />
      Download
    </a>
  );
}

/** Delete for good, once you confirmed it. */
function Delete({ source, writes }: { source: SourceText; writes: Writes }) {
  const [asking, setAsking] = useState(false);
  const navigate = useNavigate();
  const remove = async () => {
    setAsking(false);
    if (await writes.remove()) void navigate({ to: "/brain", replace: true });
  };
  return (
    <>
      <Button
        action="delete"
        variant="delete"
        onClick={() => {
          setAsking(true);
        }}
      >
        Delete
      </Button>
      <ConfirmDialog
        open={asking}
        title={`Delete "${source.name}"?`}
        text="The file and what I read in it go for good. The tasks, facts and notes you kept from it stay, without the way back to it. Your backups still hold a copy."
        confirm="Delete"
        keep="Keep it"
        onConfirm={() => void remove()}
        onClose={() => {
          setAsking(false);
        }}
      />
    </>
  );
}

function Head({ source, writes }: { source: SourceText; writes: Writes }) {
  const format = useFormat();
  const thread = source.kind === "thread";
  const page = pageAt(source.link);
  const about = [
    KINDS[source.kind],
    source.linked ? null : format.size(source.size_bytes),
    `added ${format.date(source.created_at)}`,
  ];
  return (
    <div className="page-head">
      <div>
        <p className="small muted">Sources</p>
        <h1 tabIndex={-1}>{source.name}</h1>
        <p className="small muted">{about.filter(Boolean).join(", ")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {source.linked ? (
          page && (
            <a className="btn" href={page} target="_blank" rel="noopener noreferrer">
              <ActionIcon action="open-elsewhere" />
              {thread ? "Open in Gmail" : "Open"}
            </a>
          )
        ) : (
          <>
            <Download id={source.id} name={source.name} />
            <Delete source={source} writes={writes} />
          </>
        )}
      </div>
    </div>
  );
}

/** What came of it, or how far going through it is. */
function Beside({ source, writes }: { source: SourceText; writes: Writes }) {
  const through = source.going_through;
  if (source.state !== "ready") return null;
  return (
    <section className="sec" aria-label="What I found in it">
      <h2>What I found in it</h2>
      {through?.capture_id ? (
        <Link className="link" to={addedAt(through.capture_id)}>
          See what came of it
        </Link>
      ) : (
        <p className="muted">
          {through?.state === "done" ? "Nothing for you to do." : "I haven't gone through it."}
        </p>
      )}
      {!through && !source.linked && (
        <div>
          <Button action="run" onClick={() => void writes.goThrough()}>
            Go through it
          </Button>
        </div>
      )}
    </section>
  );
}

function State({ source, writes }: { source: SourceText; writes: Writes }) {
  const doing = doingWords(source);
  const failure = failureOf(source);
  return (
    <>
      {writes.refused && <Warning>{writes.refused}</Warning>}
      {doing && <Working words={doing} />}
      {failure && (
        <>
          <Warning>{failure.why}</Warning>
          <div>
            <Button
              action="run"
              onClick={() => void (failure.step === "go" ? writes.goThrough() : writes.readAgain())}
            >
              Try now
            </Button>
          </div>
        </>
      )}
      {source.state === "unreadable" && <p>{UNREADABLE} Download it to open it in another app.</p>}
    </>
  );
}

export function SourcePage({ id, passage }: { id: string; passage: number | undefined }) {
  const { data: source, error } = useQuery(sourceQuery(id, partOf(passage ?? 0)));
  const writes = useSourceWrites(id);
  const gone = isGone(error);
  if (gone || (error && !source))
    return (
      <div className="narrow source">
        <h1 tabIndex={-1}>{gone ? "I don't have this file any more" : "I couldn't open this"}</h1>
        <p className="muted">
          {gone ? "It was deleted. What you kept from it is still here." : "Try again in a moment."}
        </p>
      </div>
    );
  if (!source) return null;
  return (
    <div className="source">
      <Head source={source} writes={writes} />
      <div className="aside">
        <div className="page">
          <State source={source} writes={writes} />
          {source.linked && (
            <p className="muted">
              {source.kind === "thread"
                ? "These are the excerpts I kept. The emails stay in Gmail."
                : "These are the excerpts I kept. The notes stay where they are."}
            </p>
          )}
          {source.state === "ready" && (
            <PassagesText id={id} passage={passage} excerpts={source.linked} />
          )}
        </div>
        <Beside source={source} writes={writes} />
      </div>
    </div>
  );
}
