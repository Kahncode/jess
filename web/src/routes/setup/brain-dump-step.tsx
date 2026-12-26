// Onboarding, Brain dump then What I understood (setup-onboarding-2.js; features §4b): everything on your mind, said or
// typed, kept and sorted as any note, then its review. Sorting needs a model: without one, the step leads to Models.

import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { type SubmitEvent, useEffect, useEffectEvent, useState } from "react";

import { api } from "@/api/client";
import { Card, Warning } from "@/components/surfaces";
import { Review } from "@/routes/added/review";
import { choicesQuery, isPicked } from "@/routes/models/data";
import { refusalText } from "@/routes/settings/data";
import { Say, StepEnd } from "@/routes/setup/frame";
import { onboardingQuery } from "@/routes/setup/progress";
import { StepContext, useStep, useStepSubmit } from "@/routes/setup/step";
import { useAdding } from "@/shell/adding/context";
import { MicButton } from "@/shell/adding/mic";
import { reviewQuery } from "@/shell/adding/queries";
import { ReadingView } from "@/shell/adding/reading";
import { BlockedView, HoldingView, RecordingView } from "@/shell/adding/recording";
import { useWrite } from "@/shell/undo-context";

const TITLE = "Tell me what's on your mind";
const NOTHING_BESIDE = { spaceId: null, projectId: null, labelIds: [], priority: null };

/** No model yet: what you say couldn't be sorted. */
function NoModel() {
  const router = useRouter();
  return (
    <form
      className="contents"
      onSubmit={(event) => {
        event.preventDefault();
        const back = encodeURIComponent(router.state.location.href);
        void router.navigate({ href: `/setup/models?then=${back}` });
      }}
    >
      <Say title={TITLE}>
        I need a model to sort what you tell me, and I have none yet. Set it up first, then we come
        back here.
      </Say>
      <StepEnd go="Set up models" action="connect" />
    </form>
  );
}

/** What the microphone shows in the step, in place of the + 's panel, which the onboarding hasn't. */
function Speaking() {
  const { view } = useAdding();
  switch (view?.name) {
    case "recording":
      return <RecordingView />;
    case "holding":
      return <HoldingView />;
    case "blocked":
      return <BlockedView problem={view.problem} />;
    case "reading":
      return <ReadingView key={view.id} id={view.id} />;
    default:
      return null;
  }
}

const SPEAKING: readonly (string | undefined)[] = ["recording", "holding", "blocked", "reading"];

/** Leaving the step closes what the microphone showed, or the app would open on it. A recording goes on. */
function useCloseOnLeaving() {
  const { view, show } = useAdding();
  const leave = useEffectEvent(() => {
    if (view && view.name !== "recording" && view.name !== "holding") show(null);
  });
  useEffect(
    () => () => {
      leave();
    },
    [],
  );
}

function Dump({ some, onSorted }: { some: boolean; onSorted: () => void }) {
  const { view, addText } = useAdding();
  const [text, setText] = useState("");
  // Some of it was pasted: it may be anyone's words, so it goes as outside material
  const [pasted, setPasted] = useState(false);
  const [refused, setRefused] = useState("");
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const said = text.trim();
    if (!said) {
      if (some) onSorted();
      else setRefused("Say or type something first, or skip this for now.");
      return;
    }
    setRefused("");
    addText(said, pasted ? "pasted" : "typed", NOTHING_BESIDE)
      .then(onSorted)
      .catch(() => {
        setRefused("I couldn't save this on your device. Try again.");
      });
  };
  const speaking = SPEAKING.includes(view?.name);
  return (
    <>
      <Say title={TITLE}>Anything, in any order. I sort it and show you what I understood.</Say>
      {speaking ? (
        <Card label="Your note">
          <Speaking />
        </Card>
      ) : (
        <form className="contents" onSubmit={submit}>
          <Card>
            <div className="flex items-center gap-4">
              <MicButton />
              <span>
                Tap, and talk for as long as you like
                <br />
                <span className="small muted">Or type below, one thing after another</span>
              </span>
            </div>
            <textarea
              className="write"
              rows={6}
              aria-label="Type it"
              placeholder="Book the train, call the bank, something about the boiler"
              value={text}
              onChange={({ target }) => {
                setText(target.value);
                if (!target.value) setPasted(false);
              }}
              onPaste={() => {
                setPasted(true);
              }}
            />
          </Card>
          {refused && <Warning>{refused}</Warning>}
          <StepEnd go="Sort it" action="sort" />
        </form>
      )}
    </>
  );
}

/** Whether any of them is still being written down or sorted. */
function useSorting(ids: readonly string[]): boolean {
  const { kept } = useAdding();
  const there = ids.filter((id) => !kept.some((each) => each.id === id));
  return useQueries({
    queries: there.map((id) => reviewQuery(id)),
    combine: (results) =>
      results.some(({ data }) => {
        const capture = data?.capture;
        return (capture?.state === "waiting" || capture?.state === "to_sort") && !capture.failure;
      }),
  });
}

/** What I understood: the review of each note given here. */
function Understood({ ids, onBack }: { ids: readonly string[]; onBack: () => void }) {
  const flow = useStep();
  const write = useWrite();
  const queryClient = useQueryClient();
  const sorting = useSorting(ids);
  const { submit, busy, refused } = useStepSubmit(
    async () => {
      const body = { key: flow.step.id };
      const { value } = await write((init) =>
        api.POST("/api/onboarding/confirm", { body, ...init }),
      );
      queryClient.setQueryData(onboardingQuery.queryKey, value);
    },
    (error) => refusalText(error, {}),
  );
  return (
    <>
      {ids.map((id) => (
        <section key={id} className="added-page">
          <Review id={id} />
        </section>
      ))}
      <form className="contents" onSubmit={submit}>
        {sorting && (
          <p className="small muted">
            You can go on: I finish this by myself, and my questions wait in your Inbox.
          </p>
        )}
        {refused && <Warning>{refused}</Warning>}
        <StepContext value={{ ...flow, skip: null, back: onBack }}>
          <StepEnd go="Continue" busy={busy} />
        </StepContext>
      </form>
    </>
  );
}

/** The notes given in this step: in the onboarding, all since the app opened, also when you come back to it. */
function useGiven(): string[] {
  const { added } = useAdding();
  const { data: progress } = useQuery(onboardingQuery);
  const [before] = useState(() => new Set(added.map(({ id }) => id)));
  const given = progress?.finished_at ? added.filter(({ id }) => !before.has(id)) : added;
  return given.map(({ id }) => id);
}

export function BrainDumpStep() {
  const { data: choices } = useQuery(choicesQuery);
  const { view } = useAdding();
  const ids = useGiven();
  // How many there were when you went back to add more: the next one shows the review again
  const [more, setMore] = useState<number | null>(null);
  useCloseOnLeaving();
  if (!choices) return null;
  if (!isPicked(choices)) return <NoModel />;
  const speaking = SPEAKING.includes(view?.name);
  if (ids.length > (more ?? 0) && !speaking)
    return (
      <Understood
        ids={ids}
        onBack={() => {
          setMore(ids.length);
        }}
      />
    );
  return (
    <Dump
      some={ids.length > 0}
      onSorted={() => {
        setMore(null);
      }}
    />
  );
}
