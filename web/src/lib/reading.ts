// Reading aloud (tech §6.5): one text at a time in the whole app, which goes on when the screen changes. Each part is
// asked for once little is left to hear, so stopping pays for little that was not heard, and its sound is played as it
// comes, right after the last one's. Nothing of it is kept.

import { useSyncExternalStore } from "react";

import { CSRF_HEADER, errorCode } from "@/lib/api";
import { keepScreenOn } from "@/lib/screen-on";
import { noteAnswer } from "@/lib/updating";

export interface NowReading {
  /** What is read: an id its button gives. */
  id: string;
  state: "starting" | "playing" | "paused" | "failed";
  /** Failed: the API's `error`, or null when it gave none. */
  code: string | null;
}

// The next part is asked for when this much is left to hear
const AHEAD_SECONDS = 10;
// Sound is played in pieces of at least this, the first a little later, so that a slow moment is not heard
const PIECE_SECONDS = 0.2;
const START_SECONDS = 0.15;
const RATE_HEADER = "X-Jess-Rate";

class ReadingError extends Error {
  constructor(readonly code: string | null) {
    super("Nothing more to hear");
  }
}

let now: NowReading | null = null;
let playing: Player | null = null;
const watchers = new Set<() => void>();

function show(next: NowReading | null) {
  now = next;
  for (const watcher of watchers) watcher();
}

const watch = (watcher: () => void) => {
  watchers.add(watcher);
  return () => {
    watchers.delete(watcher);
  };
};

/** What is read now, or why it no longer is; null: nothing. */
export const useReading = () => useSyncExternalStore(watch, () => now);

/** 16-bit samples from the bytes, and the odd byte left for the next ones. */
function samplesOf(bytes: Uint8Array): { samples: Float32Array<ArrayBuffer>; rest: Uint8Array } {
  const count = bytes.length >> 1;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const samples = new Float32Array(count);
  for (let i = 0; i < count; i++) samples[i] = view.getInt16(i * 2, true) / 32_768;
  return { samples, rest: bytes.slice(count * 2) };
}

function joined(first: Uint8Array, second: Uint8Array): Uint8Array {
  const all = new Uint8Array(first.length + second.length);
  all.set(first);
  all.set(second, first.length);
  return all;
}

/** Speech, not a ring: on an iPhone, it is then heard with the ringer off too. */
function asPlayback(on: boolean) {
  const session = (navigator as { audioSession?: { type: string } }).audioSession;
  if (session) session.type = on ? "playback" : "auto";
}

class Player {
  private readonly stopped = new AbortController();
  // Made while the button is pressed: a phone lets no sound start otherwise
  private readonly context = new AudioContext();
  private readonly letScreenGo = keepScreenOn();
  /** When the last sound asked to play ends, on the context's clock, which stops while paused. */
  private end = 0;
  /** The pieces not heard to their end, and what waits for the next to end. */
  private sounding = 0;
  private wake: () => void = () => undefined;
  private paused = false;

  constructor(
    readonly id: string,
    private readonly parts: readonly string[],
  ) {
    asPlayback(true);
    this.context.addEventListener("statechange", () => {
      // A call, or another app, took the sound: it goes on when you say so
      const { state } = this.context;
      if (this.end > 0 && !this.paused && state !== "running" && state !== "closed") this.pause();
    });
    void this.context.resume().catch(() => undefined);
    this.show("starting");
    void this.read();
  }

  pause() {
    this.paused = true;
    void this.context.suspend().catch(() => undefined);
    this.show("paused");
  }

  resume() {
    this.paused = false;
    void this.context.resume().catch(() => undefined);
    this.show(this.end > 0 ? "playing" : "starting");
  }

  /** Ends the call too, so what was not made is not paid. */
  stop() {
    this.stopped.abort();
    this.wake();
    this.close();
  }

  private show(state: NowReading["state"]) {
    show({ id: this.id, state, code: null });
  }

  private close() {
    if (this.context.state === "closed") return;
    this.letScreenGo();
    asPlayback(false);
    void this.context.close().catch(() => undefined);
  }

  private async read() {
    let failed: ReadingError | null = null;
    try {
      for (const part of this.parts) {
        await this.until(AHEAD_SECONDS);
        if (!this.goesOn()) return;
        await this.play(part);
      }
    } catch (error) {
      failed = error instanceof ReadingError ? error : new ReadingError(null);
    }
    // What came is heard to its end, also before a failure
    await this.until(0);
    if (!this.goesOn()) return;
    this.close();
    playing = null;
    show(failed && { id: this.id, state: "failed", code: failed.code });
  }

  /** Resolves once no more than `seconds` are left to hear, or it was stopped. */
  private async until(seconds: number) {
    while (this.goesOn() && this.sounding > 0 && this.end - this.context.currentTime > seconds)
      await new Promise<void>((resolve) => {
        this.wake = resolve;
      });
  }

  private goesOn = () => !this.stopped.signal.aborted;

  private async play(part: string) {
    const response = await fetch("/api/reading", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", [CSRF_HEADER]: "1" },
      body: JSON.stringify({ text: part }),
      signal: this.stopped.signal,
    });
    noteAnswer(response);
    if (!response.ok || !response.body) throw new ReadingError(await errorCode(response));
    const rate = Number(response.headers.get(RATE_HEADER));
    const reader = response.body.getReader();
    let held: Uint8Array = new Uint8Array();
    for (;;) {
      const { done, value } = await reader.read();
      if (value) held = joined(held, value);
      if (done || held.length >= rate * 2 * PIECE_SECONDS) {
        const { samples, rest } = samplesOf(held);
        held = rest;
        this.schedule(samples, rate);
      }
      if (done) return;
    }
  }

  /** Play it right after what is there. */
  private schedule(samples: Float32Array<ArrayBuffer>, rate: number) {
    if (!samples.length || !this.goesOn()) return;
    const buffer = this.context.createBuffer(1, samples.length, rate);
    buffer.copyToChannel(samples, 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.context.destination);
    source.addEventListener("ended", () => {
      this.sounding--;
      this.wake();
    });
    const { currentTime } = this.context;
    const start = this.end > currentTime ? this.end : currentTime + START_SECONDS;
    source.start(start);
    this.sounding++;
    const first = this.end === 0;
    this.end = start + buffer.duration;
    if (first && !this.paused) this.show("playing");
  }
}

/** Read these parts, in place of what is read now. Call it from a press. */
export function read(id: string, parts: readonly string[]) {
  playing?.stop();
  playing = null;
  if (!parts.length || typeof AudioContext === "undefined") {
    show({ id, state: "failed", code: null });
    return;
  }
  playing = new Player(id, parts);
}

export const pauseReading = () => playing?.pause();
export const resumeReading = () => playing?.resume();

/** You saw why this one failed: it is not said again on the next screen. */
export function failureSeen(id: string) {
  if (now?.id === id && now.state === "failed") show(null);
}

/** Stop, or take away why it failed. */
export function stopReading() {
  playing?.stop();
  playing = null;
  if (now) show(null);
}
