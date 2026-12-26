// Recordings that wait (daily-5-capture.js, Waiting to go): each says why, with Try now and Delete. One the app's
// closing cut is offered again, and one you asked to read first waits for you.

import { Button, LinkButton } from "@/components/button";
import { Icon } from "@/components/icon";
import { useAdding } from "@/shell/adding/context";
import { useDeleteNote, useTryNow, useWaitingNotes, type WaitingNote } from "@/shell/adding/notes";
import { lasts, RECORDING_WAITS, refusedWords } from "@/shell/adding/words";
import { useFormat } from "@/shell/format";

const waitingTitle = (many: number) =>
  many === 1 ? "1 recording is waiting" : `${String(many)} recordings are waiting`;

/** While you type: how many wait, and the way to them. */
export function WaitingLine() {
  const { show } = useAdding();
  const { length } = useWaitingNotes();
  if (!length) return null;
  return (
    <p className="add-why small">
      <Icon name="mic" />
      <LinkButton
        onClick={() => {
          show({ name: "waiting" });
        }}
      >
        {waitingTitle(length)}
      </LinkButton>
    </p>
  );
}

function useWhy({ here, there }: WaitingNote): string {
  const { why } = useAdding();
  if (there?.state === "to_read") return "Its text is ready for you to read.";
  if (there) return there.why ?? "I couldn't write this down yet.";
  if (here?.state === "open") return "It was cut when the app closed. What you said is saved.";
  return (here && refusedWords(here)) ?? (why ? RECORDING_WAITS[why] : "On its way.");
}

function Ends({ note }: { note: WaitingNote }) {
  const { show, send, resume } = useAdding();
  const tryNow = useTryNow();
  const { id, here, there } = note;
  if (there?.state === "to_read")
    return (
      <Button
        action="show"
        onClick={() => {
          show({ name: "reading", id });
        }}
      >
        Read it
      </Button>
    );
  if (!there && here?.state === "open")
    return (
      <>
        <Button
          action="show"
          onClick={() => {
            resume(id, true);
          }}
        >
          Read first
        </Button>
        <Button
          action="send"
          onClick={() => {
            resume(id, false);
          }}
        >
          Send
        </Button>
      </>
    );
  if (here?.refused !== undefined) return null;
  return (
    <Button
      action="run"
      onClick={() => {
        if (there) tryNow(id);
        else send();
      }}
    >
      Try now
    </Button>
  );
}

function Note({ note }: { note: WaitingNote }) {
  const format = useFormat();
  const remove = useDeleteNote();
  const why = useWhy(note);
  const { id, at, here, there } = note;
  const when = format.when(new Date(at));
  return (
    <div role="listitem" className="waiting-note">
      <div className="added-line">
        <Icon name="mic" />
        <span className="text">
          <span>{here ? `${when}, ${lasts(here.length)}` : when}</span>
          <span className="small muted">{why}</span>
        </span>
      </div>
      <div className="add-ends">
        <Button
          action="delete"
          onClick={() => {
            remove(id, there !== undefined);
          }}
        >
          Delete
        </Button>
        <span className="grow" />
        <Ends note={note} />
      </div>
    </div>
  );
}

export function WaitingView() {
  const { show } = useAdding();
  const notes = useWaitingNotes();
  return (
    <>
      <h3>{notes.length ? waitingTitle(notes.length) : "Nothing is waiting"}</h3>
      <div role="list" className="waiting-notes">
        {notes.map((note) => (
          <Note key={note.id} note={note} />
        ))}
      </div>
      <LinkButton
        onClick={() => {
          show({ name: "typing" });
        }}
      >
        Back to adding
      </LinkButton>
    </>
  );
}
