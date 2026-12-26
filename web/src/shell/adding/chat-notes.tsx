// Recordings said to a chat (features §5, D110): once Jess wrote one down, its text is said there, unless you read it
// first, and the recording is forgotten. It waits as any other until then, the app closed too.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { ApiError } from "@/api/client";
import { forgetKept, type KeptRecording } from "@/lib/captures-kept";
import { useAdding } from "@/shell/adding/context";
import { useSayNote } from "@/shell/adding/notes";
import { reviewQuery } from "@/shell/adding/queries";
import { useSay } from "@/shell/undo-context";

function ChatNote({ note }: { note: KeptRecording }) {
  const { data, error } = useQuery(reviewQuery(note.id));
  const sayNote = useSayNote();
  const line = useSay();
  const done = useRef(false);
  const capture = data?.capture;
  const text = capture?.state === "to_read" && !note.readFirst ? capture.text : null;
  useEffect(() => {
    // Deleted on another device
    if (error instanceof ApiError && error.status === 404) void forgetKept(note.id);
  }, [error, note.id]);
  useEffect(() => {
    if (!text || done.current) return;
    done.current = true;
    // Refused: it stays under what waits, to read and send again
    void sayNote(note, text).then((refused) => {
      if (refused) line(refused);
    });
  }, [text, note, sayNote, line]);
  return null;
}

export function ChatNotes() {
  const { kept } = useAdding();
  return kept.map((each) =>
    each.kind === "recording" && each.chat && each.state === "sent" ? (
      <ChatNote key={each.id} note={each} />
    ) : null,
  );
}
