// Settings, How you write (setup-you-write.js; features §14, D145): what Jess writes in your name, with a part for each
// place and audience, a line learned from your drafts to add, and the interview. Without any, only what starts it.

import { useQuery } from "@tanstack/react-query";
import { useBlocker } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Working } from "@/components/progress";
import { Card, Warning } from "@/components/surfaces";
import { connectionsQuery } from "@/routes/connect/data";
import { useInbox } from "@/routes/inbox/data";
import { refusalText } from "@/routes/settings/data";
import { Answers } from "@/routes/today/answers";
import { AddPart } from "@/routes/writing/adding";
import {
  HOW_YOU_WRITE,
  type Interview,
  isTyped,
  NOTHING_TYPED,
  type Part,
  type Typed,
  whereOf,
  type Writing,
  writingQuery,
} from "@/routes/writing/data";
import { GonePart, PartField } from "@/routes/writing/part";
import { useDrafts } from "@/routes/writing/use-drafts";
import { useInterview } from "@/routes/writing/use-interview";
import { usePartWrites } from "@/routes/writing/writes";
import { useFormat } from "@/shell/format";

const PURPOSE = "For what I write in your name.";

type TheInterview = ReturnType<typeof useInterview>;

function StartInterview({ about, first }: { about: TheInterview; first: string }) {
  const { interview, busy, start } = about;
  if (interview?.state === "reading") return <Working words="Reading emails you sent" />;
  const left = interview?.state === "open" || interview?.state === "ready";
  return (
    <div>
      <Button
        action={first === "Start" && !left ? "run" : "talk"}
        variant="primary"
        aria-disabled={busy || undefined}
        onClick={() => {
          if (!busy) start();
        }}
      >
        {left ? "Go on with the interview" : first}
      </Button>
    </div>
  );
}

function InterviewSaid({ about: { problem, refused } }: { about: TheInterview }) {
  return (
    <>
      {problem && (
        <Warning>I couldn&apos;t read emails you sent. You can go on without them.</Warning>
      )}
      {refused && <Warning>{refused}</Warning>}
    </>
  );
}

function Head({ children, end }: { children: ReactNode; end?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="flex-1 basis-[320px]">
        <h2>How you write</h2>
        <p className="muted">{children}</p>
      </div>
      {end}
    </div>
  );
}

function Empty() {
  const interview = useInterview();
  return (
    <div className="page max-w-[720px]">
      <Head>{PURPOSE} So far I write plainly, in the language they wrote in.</Head>
      <Card>
        <h3>Let me learn how you write</h3>
        <p>
          I read 30 emails you sent, then ask you what they don&apos;t tell me. About 10 minutes,
          and you can stop anywhere.
        </p>
        <InterviewSaid about={interview} />
        <StartInterview about={interview} first="Start" />
      </Card>
    </div>
  );
}

/** The lines learned from what you change in drafts, to add to a part (jess/commands/writing/corrections.py). */
function Learned() {
  const { cards } = useInbox();
  return (
    <Answers
      cards={cards.filter(({ card }) => card.kind === "writing.line")}
      back={`/settings/${HOW_YOU_WRITE}`}
    />
  );
}

function ReadFrom({ interview }: { interview: Interview | null }) {
  const format = useFormat();
  // Until you answer its changes, at its end, nothing of an interview is on the page
  const done = interview?.state === "done" ? interview : null;
  const from = [
    ...(done?.emails ? [`${String(done.emails)} emails you sent`] : []),
    ...(done ? [`your interview on ${format.shortDay(done.begun_at)}`] : []),
    "what you change in my drafts",
  ];
  const all =
    from.length > 1 ? `${from.slice(0, -1).join(", ")}, and ${from.at(-1) ?? ""}` : from[0];
  return <p className="small muted">Read from {all}. It holds how you write, never what about.</p>;
}

/** Going to another page, or closing the app, asks first while something typed isn't saved. */
function AskBeforeLeaving({ unsaved }: { unsaved: boolean }) {
  const { status, proceed, reset } = useBlocker({
    shouldBlockFn: ({ current, next }) => unsaved && current.pathname !== next.pathname,
    enableBeforeUnload: () => unsaved,
    withResolver: true,
  });
  return (
    <ConfirmDialog
      open={status === "blocked"}
      title="Leave without saving?"
      text="What you typed on this page isn't saved, and would be lost."
      confirm="Leave it unsaved"
      keep="Stay here"
      onConfirm={() => proceed?.()}
      onClose={() => reset?.()}
    />
  );
}

const REMOVING = {
  part_changed: "It was changed elsewhere since. Look at it again before you remove it.",
  part_not_found: "It was removed already.",
};

function Page({ writing }: { writing: Writing }) {
  const everywhere = writing.parts[0]?.id ?? "";
  const { data: accounts = [] } = useQuery(connectionsQuery);
  const interview = useInterview();
  const writes = usePartWrites(everywhere);
  const drafts = useDrafts(writing, writes);
  const [adding, setAdding] = useState<Typed | null>(null);
  const [refused, setRefused] = useState("");
  const { refetch } = useQuery(writingQuery);
  const remove = async (part: Part) => {
    setRefused("");
    try {
      await writes.remove(part);
      drafts.drop(part.id);
    } catch (error) {
      setRefused(refusalText(error, REMOVING));
      await refetch();
    }
  };
  return (
    <div className="page max-w-[720px]">
      <Head end={<StartInterview about={interview} first="Interview me again" />}>
        {PURPOSE} You write differently to a client and to a friend, so each has its part.
      </Head>
      <InterviewSaid about={interview} />
      <Learned />
      {writing.parts.map((part) => (
        <PartField
          key={part.id}
          part={part}
          where={
            part.id === everywhere
              ? "I read it for anything I write as you"
              : whereOf(part, accounts)
          }
          cap={writing.cap}
          draft={drafts.drafts[part.id]}
          onType={(text) => {
            drafts.type(part, text);
          }}
          onKeepMine={(draft) => void drafts.keepMine(draft)}
          onKeepSaved={(draft) => void drafts.keepSaved(draft)}
          onRemove={part.id === everywhere ? undefined : () => void remove(part)}
        />
      ))}
      {drafts.gone.map((draft) => (
        <GonePart
          key={draft.part.id}
          draft={draft}
          onAddAgain={() => void drafts.addAgain(draft)}
          onDrop={() => {
            drafts.drop(draft.part.id);
          }}
        />
      ))}
      {refused && <Warning>{refused}</Warning>}
      {adding && (
        <AddPart
          typed={adding}
          cap={writing.cap}
          onType={setAdding}
          onAdd={async (part) => {
            await writes.add(part);
            setAdding(null);
          }}
          onClose={() => {
            setAdding(null);
          }}
        />
      )}
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" disabled={!drafts.canSave} onClick={() => void drafts.save()}>
          Save
        </Button>
        {!adding && writing.parts.length <= writing.most && (
          <Button
            action="add"
            onClick={() => {
              setAdding(NOTHING_TYPED);
            }}
          >
            Add a place or an audience
          </Button>
        )}
      </div>
      <ReadFrom interview={interview.interview} />
      <AskBeforeLeaving unsaved={drafts.unsaved || (adding !== null && isTyped(adding))} />
    </div>
  );
}

const UNREADABLE = {
  writing_unreadable:
    "The page's file was edited by hand, and I can't read it as it is now. Put its parts back as they were.",
};

export function HowYouWrite() {
  const { data: writing, error } = useQuery(writingQuery);
  // Once there was something on it, what you typed stays, also when all of it is removed elsewhere
  const [filled, setFilled] = useState(false);
  const has = writing?.parts.some(({ text }, i) => i > 0 || text !== "") ?? false;
  if (has && !filled) setFilled(true);
  if (!writing) return error ? <Warning>{refusalText(error, UNREADABLE)}</Warning> : null;
  return has || filled ? <Page writing={writing} /> : <Empty />;
}
