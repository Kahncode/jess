// Read first (daily-5-capture.js): the text of a recording, to correct before it goes. Until it is written down, the
// panel says where it is; closed meanwhile, it waits with the others.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import type { KeptRecording } from "@/lib/captures-kept";
import { useAdding } from "@/shell/adding/context";
import { useDeleteNote, useSayNote, useTryNow } from "@/shell/adding/notes";
import { reviewQuery } from "@/shell/adding/queries";
import { RECORDING_WAITS, refusedWords } from "@/shell/adding/words";

/** Send the text as corrected: to its chat, or to be sorted. */
function useSendText(id: string, forChat: KeptRecording | undefined) {
  const { show, note } = useAdding();
  const sayNote = useSayNote();
  const [failed, setFailed] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const go = async (text: string) => {
    setSending(true);
    setFailed(null);
    try {
      if (forChat) {
        const refused = await sayNote(forChat, text);
        if (refused) setFailed(refused);
        else show(null);
        return;
      }
      const params = { path: { capture_id: id } };
      await send((init) =>
        api.PUT("/api/captures/{capture_id}/text", { params, body: { text }, ...init }),
      );
      note({ id, name: text, kind: "recording" });
      show({ name: "typing" });
    } catch {
      setFailed("I couldn't get this. Try again.");
    } finally {
      setSending(false);
    }
  };
  return { go, failed, sending };
}

function Text({ id, text, forChat }: { id: string; text: string; forChat?: KeptRecording }) {
  const [typed, setTyped] = useState(text);
  const { go, failed, sending } = useSendText(id, forChat);
  const { show } = useAdding();
  const remove = useDeleteNote();
  return (
    <>
      <textarea
        className="write"
        rows={7}
        aria-label="Your note"
        autoFocus
        value={typed}
        onChange={(event) => {
          setTyped(event.target.value);
        }}
      />
      {failed && <Warning>{failed}</Warning>}
      <div className="add-ends">
        <Button
          action="close"
          onClick={() => {
            remove(id, true);
            show({ name: "typing" });
          }}
        >
          Discard
        </Button>
        <span className="grow" />
        <Button
          action="send"
          variant="primary"
          disabled={sending || !typed.trim()}
          onClick={() => void go(typed.trim())}
        >
          Send
        </Button>
      </div>
    </>
  );
}

export function ReadingView({ id }: { id: string }) {
  const { kept, why, send: sendAll } = useAdding();
  const tryNow = useTryNow();
  const here = kept.find((each) => each.id === id);
  const recording = here?.kind === "recording" ? here : undefined;
  const there = recording === undefined || recording.state === "sent";
  const { data } = useQuery({ ...reviewQuery(id), enabled: there });
  const capture = there ? data?.capture : undefined;
  if (capture?.state === "to_read")
    return (
      <>
        <h3>Your note</h3>
        <Text id={id} text={capture.text ?? ""} {...(recording?.chat && { forChat: recording })} />
      </>
    );
  const stuck = there
    ? capture?.failure && (capture.why ?? "I couldn't write this down yet.")
    : (refusedWords(recording) ?? (why && RECORDING_WAITS[why]));
  return (
    <>
      <h3>Your note</h3>
      {stuck ? (
        <>
          <p className="muted">{stuck}</p>
          {recording?.refused === undefined && (
            <div className="add-ends">
              <Button
                action="run"
                onClick={() => {
                  if (there) tryNow(id);
                  else sendAll();
                }}
              >
                Try now
              </Button>
            </div>
          )}
        </>
      ) : (
        <Working words="Writing down what you said" />
      )}
    </>
  );
}
