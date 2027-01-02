// Listen, on any text Jess wrote (features §22, tech §6.5). There is none until a model that reads aloud was picked.
// What is read goes on when its screen is left: the frame then shows its Pause and Stop (`ReadingBar`).

import { useQuery } from "@tanstack/react-query";
import { useEffect, useSyncExternalStore } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { ListenControl } from "@/components/listen";
import {
  failureSeen,
  type NowReading,
  pauseReading,
  read,
  resumeReading,
  stopReading,
  useReading,
} from "@/lib/reading";
import { inParts, spokenWords } from "@/lib/spoken";
import { choicesQuery } from "@/routes/models/data";
import { useFormat } from "@/shell/format";

const ANOTHER = "The voice I read with is gone. Pick another in Settings, Tools and models.";
const FAILED: Record<string, string> = {
  over_limit:
    "Reading this would go over a spending limit, so I didn't. You can raise it in Settings, Tools and models.",
  model_gone: ANOTHER,
  no_voice_model: ANOTHER,
  no_model_key:
    "I have no place to get a voice from. Add an OpenRouter key in Settings, Connections.",
  model_key_refused: "OpenRouter refuses my key. Replace it in Settings, Connections.",
  models_rest: "The model I read with is at its limit, or down. Try again later.",
  no_credit: "Your OpenRouter account, or its key, has no credit left.",
  updating: "I'm updating, so I can't read aloud until I'm back.",
};

function failedWords(now: NowReading | null): string | undefined {
  if (now?.state !== "failed") return undefined;
  return FAILED[now.code ?? ""] ?? "I couldn't read this aloud. Try again.";
}

const stateOf = (now: NowReading | null) => (!now || now.state === "failed" ? "idle" : now.state);

// The texts whose own Listen is on the screen
const shown = new Map<string, number>();
const watchers = new Set<() => void>();

function count(id: string, by: 1 | -1) {
  shown.set(id, (shown.get(id) ?? 0) + by);
  if (!shown.get(id)) shown.delete(id);
  for (const watcher of watchers) watcher();
}

const watch = (watcher: () => void) => {
  watchers.add(watcher);
  return () => {
    watchers.delete(watcher);
  };
};

const CONTROLS = { onPause: pauseReading, onResume: resumeReading, onStop: stopReading };

export interface ListenTo {
  /** One for each text of the app, the same each time it is shown. */
  id: string;
  /** As Jess wrote it, with its Markdown and its marked dates. */
  text: string;
  /** What it is, for a screen reader: "this reply". */
  what: string;
}

/** Whether something reads aloud: a model was picked. */
function useVoice(): boolean {
  const { data: choices } = useQuery(choicesQuery);
  return Boolean(choices?.roles.some(({ role, own }) => role === "text_to_speech" && own.length));
}

export function Listen({ id, text, what }: ListenTo) {
  const voice = useVoice();
  const format = useFormat();
  const reading = useReading();
  const mine = reading?.id === id ? reading : null;
  const words = voice ? spokenWords(format, text) : "";
  const there = Boolean(words) || mine !== null;
  useEffect(() => {
    if (!there) return;
    count(id, 1);
    return () => {
      count(id, -1);
      failureSeen(id);
    };
  }, [id, there]);
  if (!there) return null;
  return (
    <ListenControl
      what={what}
      state={stateOf(mine)}
      failed={failedWords(mine)}
      onListen={() => {
        read(id, inParts(words));
      }}
      {...CONTROLS}
    />
  );
}

/** What is still read once its screen was left. */
export function ReadingBar() {
  const reading = useReading();
  const here = useSyncExternalStore(watch, () => reading !== null && shown.has(reading.id));
  if (!reading || here) return null;
  const failed = failedWords(reading);
  return (
    <section className="reading-bar" aria-label="Reading aloud">
      {failed ? (
        <>
          <Icon name="warn" />
          <span className="grow" role="alert">
            {failed}
          </span>
          <Button small action="close" onClick={stopReading}>
            Close
          </Button>
        </>
      ) : (
        <>
          <span className="grow">Reading aloud</span>
          <ListenControl
            what="aloud"
            state={stateOf(reading)}
            onListen={stopReading}
            {...CONTROLS}
          />
        </>
      )}
    </section>
  );
}
