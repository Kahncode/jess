// Recording your voice (tech §1.16): in pieces, each on the device as it comes, so closing the app loses at most the
// last second. The screen is kept on meanwhile. What was cut, by the app closing, stays `open` with no one recording it.

import {
  changeKept,
  type ForChat,
  forgetKept,
  keepPiece,
  type KeptRecording,
  newId,
} from "@/lib/captures-kept";

/** Why there is no recording: you or the browser said no, there is no microphone, or it didn't start. */
export type MicProblem = "blocked" | "none" | "failed";

export class MicError extends Error {
  constructor(readonly problem: MicProblem) {
    super(`No recording: ${problem}`);
  }
}

const PIECE_MS = 1000;
// Speech stays clear, and an hour is 15 MB
const BITS_PER_SECOND = 32_000;
const TYPES = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];
const LOCK = "jess-recording-";
// Those of this page; other pages are asked through the browser's locks
const here = new Set<string>();

const locks = () => (navigator as { locks?: LockManager }).locks;

/** Which of these are being recorded now, here or in another tab. */
export async function beingRecorded(): Promise<ReadonlySet<string>> {
  const held = (await locks()?.query())?.held ?? [];
  const names = held.flatMap(({ name }) =>
    name?.startsWith(LOCK) ? [name.slice(LOCK.length)] : [],
  );
  return new Set([...here, ...names]);
}

async function microphone(): Promise<MediaStream> {
  const devices = (navigator as { mediaDevices?: MediaDevices }).mediaDevices;
  if (!devices || typeof MediaRecorder === "undefined") throw new MicError("none");
  try {
    return await devices.getUserMedia({ audio: true });
  } catch (error) {
    const name = error instanceof Error || error instanceof DOMException ? error.name : "";
    if (name === "NotAllowedError" || name === "SecurityError") throw new MicError("blocked");
    throw new MicError(name === "NotFoundError" ? "none" : "failed");
  }
}

/** How loud the microphone is now, 0 to 1. Without the browser's sound analysis, always 0. */
function meter(stream: MediaStream) {
  if (typeof AudioContext === "undefined") return { level: () => 0, close: () => undefined };
  const context = new AudioContext();
  const analyser = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(analyser);
  void context.resume().catch(() => undefined);
  const samples = new Float32Array(analyser.fftSize);
  return {
    level: () => {
      analyser.getFloatTimeDomainData(samples);
      const power = samples.reduce((sum, value) => sum + value * value, 0) / samples.length;
      // Speech is about 0.02 to 0.2: a root brings it up to where it is seen
      return Math.min(1, Math.sqrt(Math.sqrt(power)) * 1.4);
    },
    close: () => void context.close().catch(() => undefined),
  };
}

/** The screen stays on until this is called; it goes off by itself when the app is hidden, and is asked again after. */
function keepScreenOn(): () => void {
  let held: WakeLockSentinel | undefined;
  let over = false;
  const ask = () => {
    if (document.visibilityState !== "visible") return;
    const wakeLock = (navigator as { wakeLock?: WakeLock }).wakeLock;
    void wakeLock
      ?.request("screen")
      .then((sentinel) => {
        if (over) void sentinel.release();
        else held = sentinel;
      })
      .catch(() => undefined);
  };
  ask();
  document.addEventListener("visibilitychange", ask);
  return () => {
    over = true;
    document.removeEventListener("visibilitychange", ask);
    void held?.release();
  };
}

export class Recorder {
  readonly level: () => number;
  /** It stopped by itself: another app took the microphone, or the device has no room left. */
  onCut: () => void = () => undefined;
  private readonly began = performance.now();
  private readonly cleanups: (() => void)[] = [];
  private readonly stopped: Promise<void>;
  private pieces = 0;
  private ending = false;
  private saving: Promise<unknown> = Promise.resolve();

  private constructor(
    private readonly kept: KeptRecording,
    private readonly media: MediaRecorder,
    stream: MediaStream,
  ) {
    const { level, close } = meter(stream);
    this.level = level;
    this.cleanups.push(close, keepScreenOn(), this.claim(), () => {
      for (const track of stream.getTracks()) track.stop();
    });
    this.stopped = new Promise((resolve) => {
      media.addEventListener("stop", () => {
        resolve();
        if (!this.ending) void this.end().then(this.onCut);
      });
    });
    media.addEventListener("dataavailable", ({ data }) => {
      if (data.size) this.save(data);
    });
    media.start(PIECE_MS);
  }

  /** Start one. Throws a MicError. `chat`: where its text goes, null when it is added. */
  static async start(chat: ForChat | null): Promise<Recorder> {
    const stream = await microphone();
    try {
      const mimeType = TYPES.find((type) => MediaRecorder.isTypeSupported(type));
      const options = { audioBitsPerSecond: BITS_PER_SECOND, ...(mimeType && { mimeType }) };
      const media = new MediaRecorder(stream, options);
      const mediaType = [media.mimeType, mimeType].find(Boolean) ?? "audio/webm";
      const parts = { state: "open", readFirst: false, length: 0 } as const;
      const kept: KeptRecording = { kind: "recording", mediaType, chat, ...parts, ...newId() };
      return new Recorder(kept, media, stream);
    } catch {
      for (const track of stream.getTracks()) track.stop();
      throw new MicError("failed");
    }
  }

  get id() {
    return this.kept.id;
  }

  /** How long it is so far, in ms. */
  get length() {
    return Math.round(performance.now() - this.began);
  }

  /** End it, to be sent. False when nothing was heard at all. */
  async finish(readFirst: boolean): Promise<boolean> {
    await this.end();
    if (!this.pieces) return false;
    await changeKept(this.id, { state: "ready", readFirst });
    return true;
  }

  async discard(): Promise<void> {
    await this.end();
    await forgetKept(this.id);
  }

  private save(data: Blob) {
    const number = this.pieces++;
    const now = { ...this.kept, length: this.length };
    this.saving = this.saving
      .then(async () => {
        await keepPiece(now, number, await data.arrayBuffer());
      })
      .catch(() => {
        // No room: what is on the device already is kept, and no more is taken
        if (this.media.state !== "inactive") this.media.stop();
      });
  }

  /** Nobody else takes it for one that was cut while this goes on. */
  private claim(): () => void {
    here.add(this.kept.id);
    let release: () => void = () => undefined;
    const until = new Promise<void>((resolve) => {
      release = resolve;
    });
    void locks()
      ?.request(LOCK + this.kept.id, () => until)
      .catch(() => undefined);
    return () => {
      here.delete(this.kept.id);
      release();
    };
  }

  private async end(): Promise<void> {
    this.ending = true;
    if (this.media.state !== "inactive") this.media.stop();
    // Its last piece comes before it says it stopped
    await this.stopped;
    await this.saving;
    for (const cleanup of this.cleanups.splice(0)) cleanup();
  }
}
