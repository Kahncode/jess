// The recording under way (features §5, D110): tap to start, then Send, Read first or Discard. Holding the mic is as in
// WhatsApp: letting go sends, sliding left cancels, sliding up goes hands-free. A finger lifted before the microphone
// opened, as when the browser asks first, leaves it hands-free: nothing said is lost.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { MicError, Recorder } from "@/lib/recorder";
import type { Added, Adding, Press, SaidIn, View } from "@/shell/adding/context";

/** Longer than this, a press is a hold. */
export const HOLD_MS = 300;
/** How far a finger slides to cancel or to go hands-free, in px. */
export const SLIDE_PX = 80;
// The click a touch ends with isn't another tap on the mic
const CLICK_AFTER_MS = 600;

interface Options {
  show: (view: View | null) => void;
  note: (added: Added) => void;
  refresh: () => Promise<void>;
  send: () => void;
}

/** Follows one finger until it lifts, slides far enough or is taken away. Returns what stops following. */
function follow(
  press: Press,
  on: { held: () => void; ends: (how: "up" | "cancel" | "free") => void },
) {
  const timer = setTimeout(on.held, HOLD_MS);
  const listening = new AbortController();
  const end = (how: "up" | "cancel" | "free") => {
    clearTimeout(timer);
    listening.abort();
    on.ends(how);
  };
  const mine =
    (act: (event: PointerEvent) => void) =>
    (event: PointerEvent): void => {
      if (event.pointerId === press.pointerId) act(event);
    };
  const move = mine((event) => {
    if (press.clientX - event.clientX > SLIDE_PX) end("cancel");
    else if (press.clientY - event.clientY > SLIDE_PX) end("free");
  });
  const { signal } = listening;
  window.addEventListener("pointermove", move, { signal });
  window.addEventListener(
    "pointerup",
    mine(() => {
      end("up");
    }),
    { signal },
  );
  window.addEventListener(
    "pointercancel",
    mine(() => {
      end("free");
    }),
    { signal },
  );
  return () => {
    clearTimeout(timer);
    listening.abort();
  };
}

interface UnderWay {
  /** null while the microphone opens. */
  recorder: Recorder | null;
  chat: SaidIn | null;
}

/** The recorder, one at a time, and its end. */
function useRecorder({ show, note, refresh, send }: Options) {
  const [recorder, setRecorder] = useState<Recorder | null>(null);
  // Also while the microphone opens. One discarded before that is no longer here, and another may be in its place
  const now = useRef<UnderWay | null>(null);
  const finish = useCallback(
    (how: "send" | "read" | "discard") => {
      const it = now.current;
      show(it?.chat ? null : { name: "typing" });
      now.current = null;
      setRecorder(null);
      if (!it?.recorder) return;
      const { recorder: ended, chat } = it;
      void (async () => {
        if (how === "discard") {
          await ended.discard();
          return;
        }
        if (!(await ended.finish(how === "read"))) return;
        // On the list before it is shown, or it would look sent
        await refresh();
        if (how === "read") show({ name: "reading", id: ended.id });
        else if (!chat) note({ id: ended.id, name: "Recording", kind: "recording" });
        send();
      })();
    },
    [note, refresh, send, show],
  );
  const start = useCallback(
    async (chat: SaidIn | null) => {
      if (now.current) return;
      const it: UnderWay = { recorder: null, chat };
      now.current = it;
      try {
        const started = await Recorder.start(chat && { ...chat, key: crypto.randomUUID() });
        if (now.current !== it) {
          await started.discard();
          return;
        }
        it.recorder = started;
        started.onCut = () => {
          if (now.current !== it) return;
          now.current = null;
          setRecorder(null);
          // The list left it out while it was recorded
          void refresh()
            .catch(() => undefined)
            .then(() => {
              if (!now.current) show({ name: "waiting" });
            });
        };
        setRecorder(started);
      } catch (error) {
        if (now.current !== it) return;
        now.current = null;
        const problem = error instanceof MicError ? error.problem : "failed";
        show({ name: "blocked", problem });
      }
    },
    [refresh, show],
  );
  return { recorder, start, finish, now };
}

export function useRecording(
  options: Options,
): Pick<Adding, "recorder" | "record" | "finish" | "hold"> {
  const { show } = options;
  const { recorder, start, finish, now } = useRecorder(options);
  const stopFollowing = useRef<() => void>(() => undefined);
  const touchedAt = useRef(-Infinity);
  useEffect(
    () => () => {
      stopFollowing.current();
    },
    [],
  );
  const record = useCallback(
    (chat: SaidIn | null) => {
      if (performance.now() - touchedAt.current < CLICK_AFTER_MS) return;
      show({ name: "recording" });
      void start(chat);
    },
    [show, start],
  );
  const hold = useCallback(
    (press: Press, chat: SaidIn | null) => {
      if (now.current) return;
      let held = false;
      touchedAt.current = Infinity;
      void start(chat);
      stopFollowing.current = follow(press, {
        held: () => {
          held = true;
          // Refused already: the panel says why
          if (now.current) show({ name: "holding" });
        },
        ends: (how) => {
          touchedAt.current = performance.now();
          if (!now.current) return;
          if (how === "cancel") finish("discard");
          else if (how === "up" && held && now.current.recorder) finish("send");
          else show({ name: "recording" });
        },
      });
    },
    [finish, now, show, start],
  );
  return useMemo(() => ({ recorder, record, finish, hold }), [recorder, record, finish, hold]);
}
