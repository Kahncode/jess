// Adding things (features §5, D108 to D110, D113), around every screen: what is added is on the device first, then
// sent; the panel; the recording under way; and what another app or Jess's icon opened it for (`?add=`).

import { useRouter } from "@tanstack/react-router";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { changeKept, forgetKept, type KeptCapture, newId } from "@/lib/captures-kept";
import { isPicture, pictureType } from "@/lib/pictures";
import { type Added, type Adding, AddingContext, EMPTY, type View } from "@/shell/adding/context";
import { ChatNotes } from "@/shell/adding/chat-notes";
import { type OnDevice, useKept } from "@/shell/adding/use-kept";
import { useRecording } from "@/shell/adding/use-recording";
import { useSpace } from "@/shell/space";

/** The panel's view, and the focus given back to what had it. */
function usePanel() {
  const [view, setView] = useState<View | null>(null);
  const before = useRef<HTMLElement | null>(null);
  const open = useRef(false);
  const show = useCallback((next: View | null) => {
    if (next && !open.current) before.current = document.activeElement as HTMLElement | null;
    if (!next && open.current && before.current?.isConnected) before.current.focus();
    open.current = next !== null;
    setView(next);
  }, []);
  return { view, show };
}

/** Adding: on the list at once, on the device, then sent. */
function useAdd({ save, send }: Pick<OnDevice, "save" | "send">) {
  const [added, setAdded] = useState<readonly Added[]>([]);
  const spaceId = useSpace();
  const note = useCallback((one: Added) => {
    setAdded((all) => [one, ...all.filter(({ id }) => id !== one.id)]);
  }, []);
  const unlist = useCallback((id: string) => {
    setAdded((all) => all.filter((each) => each.id !== id));
  }, []);
  const add = useCallback(
    async (capture: KeptCapture, name: string, content?: ArrayBuffer) => {
      note({ id: capture.id, name, kind: capture.kind });
      try {
        await save(capture, content);
      } catch (error) {
        unlist(capture.id);
        throw error;
      }
      send();
    },
    [note, save, send, unlist],
  );
  const addText = useCallback<Adding["addText"]>(
    (text, source, beside) => add({ kind: "text", source, text, beside, ...newId() }, text),
    [add],
  );
  const addFile = useCallback<Adding["addFile"]>(
    async (file) => {
      const content = await file.arrayBuffer();
      const mediaType = pictureType(file);
      if (mediaType && isPicture(file)) {
        const picture = { kind: "picture", source: "picture", mediaType, content } as const;
        await add({ ...picture, ...newId() }, file.name || "Picture");
        return;
      }
      const { name, size } = file;
      await add({ kind: "file", name, size, spaceId, ...newId() }, name, content);
    },
    [add, spaceId],
  );
  return { added, note, unlist, addText, addFile };
}

/** What the app was opened for, by Jess's icon or a share; then the address forgets it, so a reload opens nothing. */
function useOpenedFor(show: Adding["show"], record: Adding["record"]) {
  const router = useRouter();
  const done = useRef(false);
  useEffect(() => {
    const { pathname, search } = router.state.location;
    const add = (search as { add?: unknown }).add;
    if (add === undefined || done.current) return;
    done.current = true;
    if (add === "recording") record(null);
    else show({ name: "typing" });
    void router.navigate({ href: pathname, replace: true });
  }, [router, show, record]);
}

/** A recording the app's closing cut is offered as soon as it opens again. */
function useOfferCut(kept: readonly KeptCapture[], read: boolean, show: Adding["show"]) {
  const looked = useRef(false);
  useEffect(() => {
    if (!read || looked.current) return;
    looked.current = true;
    if (kept.some((each) => each.kind === "recording" && each.state === "open"))
      show({ name: "waiting" });
  }, [kept, read, show]);
}

export function AddingProvider({
  onSignedOut,
  children,
}: {
  onSignedOut: () => void;
  children: ReactNode;
}) {
  const { view, show } = usePanel();
  const [draft, setDraft] = useState(EMPTY);
  const { kept, read, save, refresh, why, send } = useKept(onSignedOut);
  const { added, note, unlist, addText, addFile } = useAdd({ save, send });
  const recording = useRecording(
    useMemo(() => ({ show, note, refresh, send }), [show, note, refresh, send]),
  );
  const { record } = recording;
  useOpenedFor(show, record);
  useOfferCut(kept, read, show);
  const value = useMemo<Adding>(
    () => ({
      ...recording,
      ...{ view, show, kept, why, send, added, note, addText, addFile, draft, setDraft },
      forget: (id) => {
        unlist(id);
        void forgetKept(id).catch(() => undefined);
      },
      resume: (id, readFirst) => {
        const cut = kept.find((each) => each.id === id);
        const forChat = cut?.kind === "recording" && cut.chat !== null;
        void changeKept(id, { state: "ready", readFirst }).then(send);
        if (readFirst) show({ name: "reading", id });
        else {
          show(forChat ? null : { name: "typing" });
          if (!forChat) note({ id, name: "Recording", kind: "recording" });
        }
      },
    }),
    [recording, view, show, kept, why, send, added, note, unlist, addText, addFile, draft],
  );
  return (
    <AddingContext value={value}>
      {children}
      <ChatNotes />
    </AddingContext>
  );
}
