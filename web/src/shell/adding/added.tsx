// What was just added, the newest first (daily-5-capture.js): each line at once, "Saved here" until Jess has it, then
// "Sorting", then what it became, with Change, or See for all that came of it.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";

import type { IconName } from "@/components/actions";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import type { KeptCapture } from "@/lib/captures-kept";
import { useUploaded } from "@/lib/upload";
import { isGone, sourceAt, sourceQuery } from "@/routes/sources/data";
import { doingWords, failureOf, UNREADABLE } from "@/routes/sources/words";
import { type Added, useAdding } from "@/shell/adding/context";
import { useTryNow } from "@/shell/adding/notes";
import { addedAt, type Capture, capturesQuery, reviewQuery } from "@/shell/adding/queries";
import { useAround } from "@/shell/adding/use-around";
import { type Became, became, refusedWords } from "@/shell/adding/words";

// The rest is in the Inbox, or sorted
const MOST = 20;
const AGAIN_MS = 5_000;

const Clip = ({ text }: { text: string }) => <span className="clip">{text}</span>;

function Line({
  name,
  note,
  icon,
  under,
  children,
}: {
  name: string;
  note: string;
  icon: IconName;
  /** Under what it says: how far its upload is. */
  under?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="added-line" role="listitem">
      <Icon name={icon} />
      <span className="text">
        <Clip text={name} />
        <span className="small muted">{note}</span>
        {under}
      </span>
      {children}
    </div>
  );
}

function Sorted({ id, name, result }: { id: string; name: string; result: Became }) {
  const router = useRouter();
  const { show } = useAdding();
  const { itemId, review } = result;
  const go = (to: string) => {
    show(null);
    void router.navigate({ href: to });
  };
  return (
    <Line name={name} note={result.words} icon={review === "needs-you" ? "inbox" : "check"}>
      {review ? (
        <Button
          action="show"
          small
          aria-label={`See ${name}`}
          onClick={() => {
            go(addedAt(id));
          }}
        >
          See
        </Button>
      ) : (
        itemId && (
          <Button
            action="edit"
            small
            aria-label={`Change ${name}`}
            onClick={() => {
              go(`/projects/${encodeURIComponent(itemId)}`);
            }}
          >
            <span className="wide">Change</span>
          </Button>
        )
      )}
    </Line>
  );
}

const DOING: Partial<Record<Capture["state"], string>> = {
  waiting: "Writing down what you said",
  to_read: "Waits for you to read it",
  undone: "Undone",
};

/** One that Jess has. */
function Sent({ id, name }: { id: string; name: string }) {
  const around = useAround();
  const tryNow = useTryNow();
  const { data: review } = useQuery(reviewQuery(id));
  const capture = review?.capture;
  const words = capture?.text ?? name;
  if (capture?.source_id) return <SentFile id={id} name={name} sourceId={capture.source_id} />;
  if (review && capture?.state === "sorted")
    return <Sorted id={id} name={words} result={became(review, around)} />;
  if (capture?.failure)
    return (
      <Line name={words} note={capture.why ?? "I couldn't sort this yet."} icon="warn">
        <Button
          action="run"
          small
          onClick={() => {
            tryNow(id);
          }}
        >
          Try now
        </Button>
      </Line>
    );
  return <Line name={words} note={(capture && DOING[capture.state]) ?? "Sorting"} icon="clock" />;
}

/** A file Jess has: how far reading and going through it is, then what came of it. */
function SentFile({ id, name, sourceId }: { id: string; name: string; sourceId: string }) {
  const router = useRouter();
  const { show } = useAdding();
  const around = useAround();
  const { data: source, error } = useQuery({
    ...sourceQuery(sourceId),
    // Jess didn't answer, as while it updates: asked again until it does
    refetchInterval: ({ state }) =>
      state.status === "error" && !isGone(state.error) ? AGAIN_MS : false,
  });
  const through = source?.going_through;
  const card = through?.state === "done" ? through.capture_id : null;
  const { data: review } = useQuery({ ...reviewQuery(card ?? id), enabled: card !== null });
  if (isGone(error)) return <Line name={name} note="I don't have it any more" icon="file" />;
  const doing = source ? doingWords(source) : "Reading it";
  if (!source || doing) return <Line name={name} note={doing ?? "Reading it"} icon="clock" />;
  if (card && review?.things.length)
    return <Sorted id={card} name={name} result={became(review, around)} />;
  const failure = failureOf(source);
  const note = failure?.why ?? (source.state === "unreadable" ? UNREADABLE : "Read and kept");
  return (
    <Line name={name} note={note} icon={failure ? "warn" : "file"}>
      <Button
        action="show"
        small
        aria-label={`Open ${name}`}
        onClick={() => {
          show(null);
          void router.navigate({ href: sourceAt(sourceId) });
        }}
      >
        Open
      </Button>
    </Line>
  );
}

/** How much of it went. Not read out at each step. */
function Uploaded({ name, share }: { name: string; share: number }) {
  const percent = Math.round(share * 100);
  return (
    <span
      className="meter"
      role="progressbar"
      aria-live="off"
      aria-label={`Sending ${name}`}
      aria-valuenow={percent}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <i style={{ width: `${String(percent)}%` }} />
    </span>
  );
}

function Here({ capture, name }: { capture: KeptCapture; name: string }) {
  const { forget } = useAdding();
  const refused = refusedWords(capture);
  const share = useUploaded(capture.id);
  if (refused === null && share !== null)
    return (
      <Line
        name={name}
        note="Sending"
        icon="clock"
        under={<Uploaded name={name} share={share} />}
      />
    );
  if (refused === null) return <Line name={name} note="Saved here" icon="clock" />;
  return (
    <Line name={name} note={refused} icon="warn">
      <Button
        action="delete"
        small
        aria-label={`Delete ${name}`}
        onClick={() => {
          forget(capture.id);
        }}
      >
        Delete
      </Button>
    </Line>
  );
}

const nameOf = (capture: KeptCapture) => {
  if (capture.kind === "text") return capture.text;
  return capture.kind === "file" ? capture.name : "Picture";
};
const nameOfSent = (capture: Capture) =>
  capture.text ?? (capture.media_type?.startsWith("image/") ? "Picture" : "Recording");

/** Those since the app opened, those still on the device and those not sorted yet, each once, the newest first. */
function useLines(): Added[] {
  const { added, kept } = useAdding();
  const { data: unsorted = [] } = useQuery(capturesQuery);
  const lines = new Map<string, Added>();
  for (const one of added) lines.set(one.id, one);
  // Recordings that wait have their own place
  for (const one of kept)
    if (one.kind !== "recording" && !lines.has(one.id))
      lines.set(one.id, { id: one.id, name: nameOf(one), kind: one.kind });
  for (const one of unsorted)
    if (one.state === "to_sort" && !lines.has(one.id))
      lines.set(one.id, { id: one.id, name: nameOfSent(one), kind: "text" });
  // Ids count up with time
  return [...lines.values()].sort((a, b) => (a.id < b.id ? 1 : -1)).slice(0, MOST);
}

export function AddedList() {
  const { kept } = useAdding();
  const lines = useLines();
  return (
    <div className="added" role="list" aria-label="Just added" aria-live="polite">
      {lines.map(({ id, name }) => {
        const here = kept.find((each) => each.id === id);
        return here ? (
          <Here key={id} capture={here} name={name} />
        ) : (
          <Sent key={id} id={id} name={name} />
        );
      })}
    </div>
  );
}
