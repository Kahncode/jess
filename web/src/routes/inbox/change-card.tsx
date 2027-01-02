// A change to a skill or a script that waits for you (daily-1-work.js, "A change from an email"): what would be different,
// Use it, Drop it. It is answered as on its page in the Brain. Someone else may have shaped its words, so all are text.

import { useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import type { ButtonAnswer } from "@/components/decision";
import { DecisionCard } from "@/components/decision";
import { Warning } from "@/components/surfaces";
import { useCardKeys } from "@/routes/inbox/answering";
import { Part } from "@/routes/inbox/beside";
import { type Card, inboxQuery } from "@/routes/inbox/data";
import { besideOf, type BesideOf } from "@/routes/inbox/time-words";
import { pageOf, titleOf } from "@/routes/library/data";
import { useOneWrite } from "@/routes/library/use-sending";
import { whyAsked } from "@/routes/library/words";
import { useDraftWrites } from "@/routes/library/writes";

/** The card goes once its change is used or dropped; one that fails its checks says so, and goes on waiting. */
export function ChangeCard({
  card,
  beside,
  onLater,
}: {
  card: Card;
  beside: BesideOf<"change">;
  onLater?: (() => void) | undefined;
}) {
  const keys = useCardKeys();
  const queryClient = useQueryClient();
  const sending = useOneWrite();
  const { use, drop } = useDraftWrites();
  const { payload } = card;
  if (payload.template !== "confirm") return null;
  const [name] = beside.names;
  const title = name ? titleOf(name) : "what scripts share";
  const answer = (write: typeof drop) => () => {
    if (sending.busy) return;
    void sending
      .run(() => write(beside.draft_id, title))
      .then(() => queryClient.invalidateQueries({ queryKey: inboxQuery.queryKey }));
  };
  const buttons: ButtonAnswer[] = [
    {
      id: "use",
      label: payload.yes_label,
      action: "confirm",
      shortcut: keys.question[0],
      onOpen: answer((id, of) => use(id, of)),
    },
    {
      id: "drop",
      label: payload.no_label,
      action: "delete",
      shortcut: keys.question[1],
      onOpen: answer(drop),
    },
  ];
  return (
    <DecisionCard
      question={payload.title}
      why={
        <div className="grid gap-2">
          <p className="muted">
            {[!beside.of_release && beside.why, whyAsked(beside)].filter(Boolean).join(" ")}
          </p>
          {sending.busy && <p role="status">Checking it. This can take a minute.</p>}
          {sending.refused && <Warning>{sending.refused}</Warning>}
        </div>
      }
      decideBy={{ text: "No rush", onLater }}
      answers={{ kind: "confirm", buttons }}
      onAnswer={() => undefined}
    />
  );
}

/** Beside it: what would be different, and the pages it changes. */
export function ChangeAside({ card }: { card: Card }) {
  const beside = besideOf(card, "change");
  if (!beside) return null;
  const { learned, names, different, before, after } = beside;
  return (
    <aside className="inbox-aside">
      <Part title="What would be different">
        {different && <p className="whitespace-pre-line">{different}</p>}
        <dl className="facts">
          <dt>Before</dt>
          <dd className="whitespace-pre-line">{before}</dd>
          <dt>After</dt>
          <dd className="whitespace-pre-line">{after}</dd>
        </dl>
        <p className="small muted">
          {names.length ? "It changes " : "It changes what scripts share."}
          {names.map((name, i) => (
            <span key={name}>
              {i > 0 && ", "}
              <Link className="link" to="/brain" search={{ open: pageOf(learned, name) }}>
                {titleOf(name)}
              </Link>
            </span>
          ))}
          {names.length === 1 && `, a ${learned}`}
          {names.length > 0 && "."}
        </p>
      </Part>
    </aside>
  );
}
