// What was just added, the newest first (daily-5-capture.js): each line at once, "Saved here" until Jess has it, then
// "Sorting", then what it became, with Change.

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";

import type { IconName } from "@/components/actions";
import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import type { KeptCapture } from "@/lib/captures-kept";
import { itemsQuery } from "@/routes/projects/data";
import { weekOf, weekQuery } from "@/routes/week/data";
import { type Added, useAdding } from "@/shell/adding/context";
import { useTryNow } from "@/shell/adding/notes";
import { type Capture, capturesQuery, reviewQuery } from "@/shell/adding/queries";
import { type Became, became, refusedWords } from "@/shell/adding/words";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";

// The rest is in the Inbox, or sorted
const MOST = 20;

const Clip = ({ text }: { text: string }) => <span className="clip">{text}</span>;

function Line({
  name,
  note,
  icon,
  children,
}: {
  name: string;
  note: string;
  icon: IconName;
  children?: React.ReactNode;
}) {
  return (
    <div className="added-line" role="listitem">
      <Icon name={icon} />
      <span className="text">
        <Clip text={name} />
        <span className="small muted">{note}</span>
      </span>
      {children}
    </div>
  );
}

/** The line of what is planned this week, for its time. */
function usePlanned() {
  const format = useFormat();
  const [first = ""] = weekOf(format.dayKey(new Date()), format.firstDayOfWeek());
  const { data: week } = useQuery(weekQuery(first));
  return (itemId: string) =>
    week?.blocks.find((block) => block.item_id === itemId)?.starts_at ?? undefined;
}

function Sorted({ name, result }: { name: string; result: Became }) {
  const router = useRouter();
  const { show } = useAdding();
  const { itemId, inbox } = result;
  const go = (to: string) => {
    show(null);
    void router.navigate({ href: to });
  };
  return (
    <Line name={name} note={result.words} icon={inbox ? "inbox" : "check"}>
      {inbox ? (
        <Button
          action="show"
          small
          aria-label={`See ${name} in your Inbox`}
          onClick={() => {
            go(inbox.card ? `/inbox?open=${encodeURIComponent(inbox.card)}` : "/inbox");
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
  const format = useFormat();
  const tryNow = useTryNow();
  const { data: review } = useQuery(reviewQuery(id));
  const { data: items = [] } = useQuery(itemsQuery(false));
  const { data: spaces = [] } = useQuery(spacesQuery);
  const plannedAt = usePlanned();
  const capture = review?.capture;
  const words = capture?.text ?? name;
  if (review && capture?.state === "sorted")
    return <Sorted name={words} result={became(review, { format, items, spaces, plannedAt })} />;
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

function Here({ capture, name }: { capture: KeptCapture; name: string }) {
  const { forget } = useAdding();
  const refused = refusedWords(capture);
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

const nameOf = (capture: KeptCapture) => (capture.kind === "text" ? capture.text : "Picture");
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
