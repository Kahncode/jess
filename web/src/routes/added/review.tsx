// What Jess made of something you added (features §5, D105; daily-5-capture.js, After a note and Shared from Android):
// what is unclear first, each with Later, then what it found in outside material, beside its source, then what is
// added, with Change on each and Undo all. The same on its page and in the onboarding. Live while Jess sorts.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";

import { ApiError } from "@/api/client";
import { Button, LinkButton } from "@/components/button";
import { type Captured, CapturedList } from "@/components/capture";
import { FoundCard } from "@/components/found";
import { Working } from "@/components/progress";
import { Outside, Warning } from "@/components/surfaces";
import type { KeptCapture } from "@/lib/captures-kept";
import { saidTitle } from "@/routes/added/found-words";
import { NothingToDo, Quotes } from "@/routes/added/said";
import { useFoundGroups } from "@/routes/added/use-found";
import { useReviewWrites } from "@/routes/added/use-review";
import {
  addedWhen,
  becameWords,
  isListed,
  isProposed,
  nameOf,
  reviewCounts,
  reviewTitle,
  saidIn,
  sourceLine,
  sourceOf,
  type Thing,
} from "@/routes/added/words";
import { AnswerList } from "@/routes/inbox/answer-list";
import { isAnswered, type Shown } from "@/routes/inbox/data";
import { useAdding } from "@/shell/adding/context";
import { useTryNow } from "@/shell/adding/notes";
import { type Capture, type Review as Reviewed, reviewQuery } from "@/shell/adding/queries";
import { useAround } from "@/shell/adding/use-around";
import { refusedWords, WAITS } from "@/shell/adding/words";
import { useAnswers } from "@/shell/answers-context";
import { useFormat } from "@/shell/format";

function Head({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="say">
      <h1 tabIndex={-1}>{title}</h1>
      {children}
    </div>
  );
}

/** Its words, on sunken paper with where they come from. */
function Source({ review }: { review: Pick<Reviewed, "capture" | "things"> }) {
  const format = useFormat();
  return (
    <Outside source={sourceLine(format, review.capture)}>
      <p className="note-text">{saidIn(review)}</p>
    </Outside>
  );
}

/** Read the note: its text, opened under the title. */
function ReadNote({ capture }: { capture: Capture }) {
  const [open, setOpen] = useState(false);
  if (!capture.text) return null;
  return (
    <>
      <LinkButton
        aria-expanded={open}
        onClick={() => {
          setOpen(!open);
        }}
      >
        {open ? "Close the note" : "Read the note"}
      </LinkButton>
      {open && <Source review={{ capture, things: [] }} />}
    </>
  );
}

/** Still on this device: why, and that it goes by itself. */
function OnDevice({ kept }: { kept: KeptCapture }) {
  const { why } = useAdding();
  const refused = refusedWords(kept);
  if (refused)
    return (
      <Head title="I couldn't take this">
        <p className="muted">{refused}</p>
      </Head>
    );
  return (
    <Head title="Saved on this device">
      <p className="muted" role="status">
        {why ? WAITS[why] : "Sending it now."}
      </p>
    </Head>
  );
}

const DOING: Partial<Record<Capture["state"], string>> = {
  waiting: "Writing down what you said",
  to_sort: "Sorting",
};

/** Not sorted yet, or not any more. */
function Unsorted({ capture }: { capture: Capture }) {
  const tryNow = useTryNow();
  const { show } = useAdding();
  const source = sourceOf(capture);
  const again = (label: string) => (
    <div>
      <Button
        action="run"
        onClick={() => {
          tryNow(capture.id);
        }}
      >
        {label}
      </Button>
    </div>
  );
  if (capture.state === "undone")
    return (
      <>
        <Head title={`I took back what I made of ${source}`}>
          <p className="muted">Nothing of it is in your lists. The note is kept.</p>
          <ReadNote capture={capture} />
        </Head>
        {again("Sort it again")}
      </>
    );
  if (capture.state === "to_read")
    return (
      <>
        <Head title="Your note waits for you to read it" />
        <div>
          <Button
            action="show"
            onClick={() => {
              show({ name: "reading", id: capture.id });
            }}
          >
            Read it
          </Button>
        </div>
      </>
    );
  if (capture.failure)
    return (
      <>
        <Head title={`I couldn't sort ${source} yet`}>
          <ReadNote capture={capture} />
        </Head>
        <Warning>{capture.why ?? "Something went wrong on my side"}</Warning>
        {again("Try now")}
      </>
    );
  return (
    <>
      <Head title={`Sorting ${source}`}>
        <ReadNote capture={capture} />
      </Head>
      <Working words={DOING[capture.state] ?? "Sorting"} />
    </>
  );
}

/** Its open questions, less those answered on this device. */
function useQuestions({ things, read }: Reviewed): Shown[] {
  const format = useFormat();
  const answers = useAnswers();
  return things
    .flatMap(({ questions }) => questions)
    .filter((card) => !isAnswered(card, read, answers))
    .map((card) => ({
      card,
      group: card.decide_by && format.day(card.decide_by) === "Today" ? "today" : "this_week",
      refusal: answers.refused[card.id],
    }));
}

type Writes = ReturnType<typeof useReviewWrites>;

function useListed(things: readonly Thing[], { change }: Writes) {
  const router = useRouter();
  const around = useAround();
  const open = (thing: Thing) => {
    if (thing.item)
      void router.navigate({ href: `/projects/${encodeURIComponent(thing.item.id)}` });
  };
  const othersOf = (thing: Thing): Captured["others"] => {
    if (thing.outcome === "nothing")
      return [
        {
          label: "Add it as a task",
          action: "add",
          onPress: () => void change(thing.id, { what: "task" }),
        },
      ];
    if (thing.outcome !== "matched") return undefined;
    return [
      {
        label: "See the one there",
        action: "show",
        onPress: () => {
          open(thing);
        },
      },
      {
        label: "Add it as another one",
        action: "add",
        onPress: () => void change(thing.id, { same_as: null }),
      },
    ];
  };
  const rows = things.map((thing) => ({
    id: thing.id,
    name: nameOf(thing),
    became: becameWords(thing, around),
    others: othersOf(thing),
  }));
  const onChange = (id: string) => {
    const thing = things.find((each) => each.id === id);
    if (thing) open(thing);
  };
  return { rows, onChange };
}

function Sorted({ review }: { review: Reviewed }) {
  const { capture, things } = review;
  const format = useFormat();
  const writes = useReviewWrites(capture.id);
  const questions = useQuestions(review);
  const proposed = things.filter(isProposed);
  const groups = useFoundGroups(proposed);
  const said = proposed.filter(({ passage }) => passage);
  const listed = things.filter(isListed);
  const { rows, onChange } = useListed(listed, writes);
  const { refused, busy } = writes;
  const undoes = review.change_set_id !== null && listed.some(({ item }) => item !== null);
  return (
    <>
      <Head title={reviewTitle(review)}>
        <p className="muted">
          {addedWhen(format, capture)}. {reviewCounts(things)}
        </p>
        {!proposed.length && <ReadNote capture={capture} />}
      </Head>
      {refused && <Warning>{refused}</Warning>}
      <AnswerList cards={questions} back={location.pathname} across />
      {proposed.length > 0 && (
        <>
          <FoundCard
            groups={groups}
            discard={said.length ? "Skip all" : undefined}
            busy={busy}
            onKeep={(kept, skipped) => void writes.keep(kept, skipped)}
            onDiscard={() => void writes.discard()}
          />
          {said.length ? (
            <section className="sec" aria-label={saidTitle(said)}>
              <h2>{saidTitle(said)}</h2>
              <Quotes things={said} />
            </section>
          ) : (
            <Source review={review} />
          )}
        </>
      )}
      <NothingToDo things={things} writes={writes} />
      {rows.length > 0 && (
        <CapturedList
          title="Added"
          things={rows}
          busy={busy}
          onChange={onChange}
          onUndoAll={undoes ? () => void writes.undoAll() : undefined}
        />
      )}
    </>
  );
}

/** What came of one thing you added, from the moment it is on the device. */
export function Review({ id }: { id: string }) {
  const { kept } = useAdding();
  const here = kept.find((each) => each.id === id);
  const waits = here && !(here.kind === "recording" && here.state === "sent");
  const { data, error } = useQuery({ ...reviewQuery(id), enabled: !waits });
  if (waits) return <OnDevice kept={here} />;
  if (data)
    return data.capture.state === "sorted" ? (
      <Sorted review={data} />
    ) : (
      <Unsorted capture={data.capture} />
    );
  if (!error) return null;
  const gone = error instanceof ApiError && error.status === 404;
  return <Head title={gone ? "I don't have this note any more" : "I couldn't read this note"} />;
}
