// Attaching what you bring from elsewhere to a chat (features §4b): the files, where they come from, then they go. A chat
// not started yet is started by it.

import { type SubmitEvent, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { api, ApiError, send } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import { MOST_DUMP_BYTES, MOST_DUMP_FILES, pathOf, sendDump } from "@/lib/dump-send";
import { useChats } from "@/shell/chats-context";
import { useFormat } from "@/shell/format";
import { useSay } from "@/shell/undo-context";
import { importFilesQuery, importsQuery } from "./data";
import { guessedFrom } from "./source";

const REFUSED: Record<string, string> = {
  too_large: "That is over 1 GB. Add it in smaller parts.",
  not_found: "This chat was deleted.",
  updating: "I'm updating. Add it again when I'm back.",
};
const refusal = (error: unknown) =>
  REFUSED[error instanceof ApiError ? (error.code ?? "") : ""] ??
  "I couldn't take these files. Try again.";

function problemWith(files: readonly File[]): string | null {
  if (!files.length) return "There is nothing in that.";
  const tooMuch = files.reduce((sum, { size }) => sum + size, 0) > MOST_DUMP_BYTES;
  if (tooMuch) return REFUSED.too_large ?? null;
  return files.length > MOST_DUMP_FILES ? "That is too many files. Put them in a zip." : null;
}

/** The files chosen, and where they come from: the name the next export of the same place is compared by. */
function From({
  files,
  busy,
  onBring,
  onClose,
}: {
  files: readonly File[];
  busy: boolean;
  onBring: (source: string) => void;
  onClose: () => void;
}) {
  const format = useFormat();
  const [first] = files;
  const [source, setSource] = useState(() => (first ? guessedFrom(first.name) : ""));
  const size = format.size(files.reduce((sum, file) => sum + file.size, 0));
  const what = files.length === 1 && first ? first.name : `${String(files.length)} files`;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (source.trim() && !busy) onBring(source.trim());
  };
  return (
    <form className="card" aria-label="Bring this over" onSubmit={submit}>
      <p className="file-name">
        {what} <span className="small muted num">{size}</span>
      </p>
      <Field
        label="Where does it come from?"
        hint="Use the same name next time, and I only show you what is new."
        placeholder="Notion"
        value={source}
        maxLength={200}
        required
        autoFocus
        onChange={({ target }) => {
          setSource(target.value);
        }}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="confirm" variant="primary" aria-disabled={busy}>
          Bring it over
        </Button>
        <Button action="close" onClick={onClose}>
          Not now
        </Button>
      </div>
    </form>
  );
}

/** Start the import in its chat, and send its files from here on. */
function useBringing(chatId: string | null, onStarted: ((chatId: string) => void) | undefined) {
  const { say } = useChats();
  const line = useSay();
  const client = useQueryClient();
  return async (files: readonly File[], source: string): Promise<string | null> => {
    let chat = chatId;
    if (chat === null) {
      const said = await say(
        { chatId: null },
        `I'm adding what I have in ${source}, to bring it over.`,
      );
      if (!("chatId" in said)) return "refused" in said ? said.refused : refusal(null);
      chat = said.chatId;
    }
    const body = {
      chat_id: chat,
      source,
      files: files.map((file) => ({ name: pathOf(file), size_bytes: file.size })),
    };
    try {
      const { value } = await send((init) => api.POST("/api/imports", { body, ...init }));
      const waited = await client.query(importFilesQuery(value.id));
      const pairs = waited.flatMap((there): [typeof there, File][] => {
        const file = files[there.number - 1];
        return file ? [[there, file]] : [];
      });
      void sendDump(value.id, pairs).catch((error: unknown) => {
        line(refusal(error));
      });
      void client.invalidateQueries({ queryKey: importsQuery(chat).queryKey });
    } catch (error) {
      // The chat it started opens all the same, so the line under it says why
      if (chatId === null) line(refusal(error));
      else return refusal(error);
    }
    if (chatId === null) onStarted?.(chat);
    return null;
  };
}

/** Under the field of a chat: the button that chooses the files, then where they come from. */
export function AddImport({
  chatId,
  onStarted,
}: {
  /** null: bringing something starts one. */
  chatId: string | null;
  onStarted?: ((chatId: string) => void) | undefined;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<readonly File[]>([]);
  const [refused, setRefused] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const bring = useBringing(chatId, onStarted);
  return (
    <div className="attached">
      {files.length > 0 && (
        <From
          files={files}
          busy={busy}
          onClose={() => {
            setFiles([]);
          }}
          onBring={(source) => {
            setBusy(true);
            void bring(files, source).then((why) => {
              setBusy(false);
              setRefused(why);
              if (why === null) setFiles([]);
            });
          }}
        />
      )}
      {refused && <Warning>{refused}</Warning>}
      <input
        ref={input}
        type="file"
        hidden
        multiple
        aria-label="Files to bring over"
        onChange={({ target }) => {
          // An empty one holds nothing, and Jess waits for no bytes of it
          const chosen = [...(target.files ?? [])].filter(({ size }) => size > 0);
          target.value = "";
          const why = problemWith(chosen);
          setRefused(why);
          setFiles(why ? [] : chosen);
        }}
      />
      {!files.length && (
        <Button action="choose-file" small onClick={() => input.current?.click()}>
          Bring files over
        </Button>
      )}
    </div>
  );
}
