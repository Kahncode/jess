// A change that waits for you, on top of its page (jess-brain-2-skills.js): why, what would be different and one
// example, in words. Code is never part of it. Until you choose, what is in use goes on.

import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { type Draft, type Learned, type SkillDraft, skillDraftQuery, titleOf } from "./data";
import { SkillForm } from "./forms";
import { useEdit } from "./use-edit";
import { useOneWrite } from "./use-sending";
import { useWaiting } from "./use-waiting";
import { refusal, whyAsked } from "./words";
import { useDraftWrites } from "./writes";

/** The lines that would differ: what is new is marked, what goes is struck out. */
function Different({ lines, more }: Pick<SkillDraft, "lines" | "more">) {
  if (!lines.length) return null;
  return (
    <div className="changes read">
      {lines.map((line, i) => (
        <p key={i}>
          {line.map(({ how, text }, j) =>
            how === "new" ? (
              <ins key={j}>{text}</ins>
            ) : how === "gone" ? (
              <del key={j}>{text}</del>
            ) : (
              text
            ),
          )}
        </p>
      ))}
      {more > 0 && (
        <p className="small muted">
          And {more} more {more === 1 ? "line" : "lines"}.
        </p>
      )}
    </div>
  );
}

/** An update put together with your version: what it brings, and what stays as you wrote it. */
function PutTogether({ lines, stays }: SkillDraft) {
  const fresh = lines
    .map((line) =>
      line
        .filter(({ how }) => how !== "gone")
        .map(({ text }) => text)
        .join("")
        .trim(),
    )
    .filter(Boolean);
  return (
    <Lines>
      {fresh.map((text, i) => (
        <Line key={`new-${String(i)}`} main="New" note={text} />
      ))}
      {stays.map(({ text, wanted }, i) => (
        <Line
          key={`stays-${String(i)}`}
          main="Stays yours"
          note={wanted ? `${text} The update wanted: “${wanted}”` : text}
        />
      ))}
    </Lines>
  );
}

/** What would be different, and the example. `changes`: the lines of a skill's text. */
export function Said({ draft, changes }: { draft: Draft; changes?: SkillDraft | undefined }) {
  if (draft.of_release && changes) return <PutTogether {...changes} />;
  return (
    <>
      {changes ? <Different {...changes} /> : draft.different && <p>{draft.different}</p>}
      <Lines>
        {changes && draft.different && <Line main="What is different" note={draft.different} />}
        {draft.before && <Line main="Now" note={draft.before} />}
        {draft.after && <Line main="With the change" note={draft.after} />}
      </Lines>
    </>
  );
}

function headline({ of_release: ofRelease, kind }: Draft, isNew: boolean): string {
  if (ofRelease) return "You and the update changed the same line";
  return isNew ? `A new ${kind} waits for you` : "One change waits for you";
}

const NOTHING = { description: "", body: "" };

function WaitingCard({ draft, name, isNew }: { draft: Draft; name: string; isNew: boolean }) {
  const isSkill = draft.kind === "skill";
  const { data: changes, error } = useQuery({ ...skillDraftQuery(draft.id), enabled: isSkill });
  const sending = useOneWrite();
  const { use, drop } = useDraftWrites();
  const { value: edit, set } = useEdit(`draft:${draft.id}`, NOTHING);
  const title = titleOf(name);
  const answer = async (write: () => Promise<unknown>) => {
    if (await sending.run(write)) set(null);
  };
  if (edit)
    return (
      <div className="card">
        <SkillForm
          title={`the change to ${title}`}
          edit={edit}
          onType={set}
          onSave={() => void answer(() => use(draft.id, title, edit.text))}
          onLeave={() => {
            set(null);
          }}
          sending={sending}
          save="Use it"
        />
      </div>
    );
  const text = changes?.text;
  const heading = headline(draft, isNew);
  return (
    <section className="card" aria-label={heading}>
      <div>
        <h3>{heading}</h3>
        <p className="muted">
          {[!draft.of_release && draft.why, whyAsked(draft)].filter(Boolean).join(" ")}
        </p>
      </div>
      <Said draft={draft} changes={changes} />
      {draft.names.length > 1 && (
        <p className="small muted">
          It also changes{" "}
          {draft.names
            .filter((each) => each !== name)
            .map(titleOf)
            .join(", ")}
          .
        </p>
      )}
      {!draft.of_release && (
        <p className="small muted">
          {isNew
            ? "Until you choose, I don't use it."
            : "Until you choose, I use the page below as it is."}
        </p>
      )}
      {error && <Warning>{refusal(error)}</Warning>}
      {sending.refused && <Warning>{sending.refused}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button
          action="confirm"
          disabled={sending.busy}
          onClick={() => void answer(() => use(draft.id, title))}
        >
          Use it
        </Button>
        {text && (
          <Button
            action="edit"
            disabled={sending.busy}
            onClick={() => {
              set({ text, base: draft.id });
            }}
          >
            Edit
          </Button>
        )}
        <Button
          action={draft.of_release ? "close" : "delete"}
          disabled={sending.busy}
          onClick={() => void answer(() => drop(draft.id, title))}
        >
          {draft.of_release ? "Keep mine as it was" : "Drop it"}
        </Button>
      </div>
    </section>
  );
}

/** `isNew`: there is no page yet, so nothing goes on below. */
export function Waiting({
  kind,
  name,
  isNew = false,
}: {
  kind: Learned;
  name: string;
  isNew?: boolean;
}) {
  return useWaiting(kind, name)?.map((draft) => (
    <WaitingCard key={draft.id} draft={draft} name={name} isNew={isNew} />
  ));
}
