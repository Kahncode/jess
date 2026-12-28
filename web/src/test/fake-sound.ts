// A stand-in for the browser's sound: what was asked to play and when, on a clock the test moves.

import { vi } from "vitest";

interface Piece {
  start: number;
  end: number;
}

export class FakeAudioContext extends EventTarget {
  static made: FakeAudioContext[] = [];
  currentTime = 0;
  state = "running";
  readonly destination = {};
  readonly pieces: Piece[] = [];
  private readonly sounding = new Set<{ end: number; over: () => void }>();

  constructor() {
    super();
    FakeAudioContext.made.push(this);
  }

  static latest(): FakeAudioContext {
    const context = FakeAudioContext.made.at(-1);
    if (!context) throw new Error("Nothing was played");
    return context;
  }

  createBuffer = (_: number, length: number, rate: number) => ({
    duration: length / rate,
    copyToChannel: () => undefined,
  });

  createBufferSource = () => {
    const source = Object.assign(new EventTarget(), {
      buffer: null as { duration: number } | null,
      connect: () => undefined,
      start: (start: number) => {
        const end = start + (source.buffer?.duration ?? 0);
        this.pieces.push({ start, end });
        this.sounding.add({ end, over: () => source.dispatchEvent(new Event("ended")) });
      },
    });
    return source;
  };

  /** Time goes by, unless it is paused. */
  pass(seconds: number) {
    if (this.state !== "running") return;
    this.currentTime += seconds;
    for (const each of this.sounding)
      if (each.end <= this.currentTime) {
        this.sounding.delete(each);
        each.over();
      }
  }

  private become(state: string) {
    this.state = state;
    this.dispatchEvent(new Event("statechange"));
    return Promise.resolve();
  }
  resume = () => this.become("running");
  suspend = () => this.become("suspended");
  close = () => this.become("closed");
}

export function fakeSound() {
  FakeAudioContext.made = [];
  vi.stubGlobal("AudioContext", FakeAudioContext);
}

/** What the API answers a part with: so many seconds of sound, in chunks that cut a sample in two. */
export function sound(seconds: number): Response {
  const rate = 1000;
  const bytes = new Uint8Array(seconds * rate * 2);
  const body = new ReadableStream({
    start(controller) {
      for (let at = 0; at < bytes.length; at += 333) controller.enqueue(bytes.slice(at, at + 333));
      controller.close();
    },
  });
  return new Response(body, { headers: { "X-Jess-Rate": String(rate) } });
}
