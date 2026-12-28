// Sending what the device keeps (tech §1.16), from the app and from its service worker, in the order it was added.
// Texts and files go side by side, so a long recording on its way holds back no line. One of each goes at a time on the
// device, whoever sends it; the id is the idempotency key, so a resend adds nothing twice.

import { CSRF_HEADER, IDEMPOTENCY_HEADER } from "@/lib/api";
import {
  changeKept,
  contentOf,
  forgetKept,
  forgetSound,
  type KeptCapture,
  keptCaptures,
  type KeptText,
} from "@/lib/captures-kept";
import { noteAnswer } from "@/lib/updating";
import { upload } from "@/lib/upload";

/** Why what waits couldn't go. */
export type Why = "offline" | "unreachable" | "updating" | "signed-out";
type Lane = "texts" | "files";

const TEXT_MS = 30_000;
const ANY_TYPE = "application/octet-stream";
// Refused for what it is: sending it again would change nothing
const FOR_GOOD: Record<number, string> = { 413: "too_large", 415: "wrong_type", 422: "unfit" };

function bodyOf({ id, source, text, beside }: KeptText): string {
  return JSON.stringify({
    id,
    source,
    text,
    space_id: beside?.spaceId ?? null,
    project_id: beside?.projectId ?? null,
    priority: beside?.priority ?? null,
    label_ids: beside?.labelIds ?? [],
  });
}

async function post(capture: KeptCapture): Promise<Response> {
  const headers = {
    Accept: "application/json",
    [CSRF_HEADER]: "1",
    [IDEMPOTENCY_HEADER]: capture.id,
  };
  const options = { method: "POST", credentials: "same-origin" } as const;
  if (capture.kind === "text")
    return fetch("/api/captures", {
      ...options,
      headers: { ...headers, "Content-Type": "application/json" },
      body: bodyOf(capture),
      signal: AbortSignal.timeout(TEXT_MS),
    });
  return upload(
    `/api/captures/${capture.id}/file?${asked(capture)}`,
    {
      ...headers,
      "Content-Type": capture.kind === "file" ? ANY_TYPE : capture.mediaType,
    },
    capture.kind === "picture" ? capture.content : await contentOf(capture.id),
    capture.id,
  );
}

/** What is said of a file beside its content. */
function asked(capture: Exclude<KeptCapture, KeptText>): string {
  if (capture.kind === "recording")
    return `source=voice&read_first=${String(capture.readFirst || capture.chat !== null)}`;
  if (capture.kind === "picture") return `source=${capture.source}`;
  const said = new URLSearchParams({ source: "file", name: capture.name });
  if (capture.spaceId) said.set("space_id", capture.spaceId);
  return said.toString();
}

/** Send one. Null once the device is done with it, else why it waits. */
async function sendOne(capture: KeptCapture): Promise<Why | null> {
  let response: Response;
  try {
    response = await post(capture);
  } catch {
    return navigator.onLine ? "unreachable" : "offline";
  }
  if (response.ok) {
    noteAnswer(response);
    if (capture.kind === "recording" && capture.chat) await forgetSound(capture.id);
    else await forgetKept(capture.id);
    return null;
  }
  if (response.status === 401) return "signed-out";
  const refused = FOR_GOOD[response.status];
  if (refused) {
    await changeKept(capture.id, { refused });
    return null;
  }
  const body = (await response.json().catch(() => null)) as { error?: unknown } | null;
  noteAnswer(response, body);
  return body?.error === "updating" ? "updating" : "unreachable";
}

/** Whether it can go: a recording once you ended it, and nothing that was refused. */
const goes = (capture: KeptCapture) =>
  capture.refused === undefined && (capture.kind !== "recording" || capture.state === "ready");

async function sendLane(lane: Lane): Promise<Why | null> {
  for (;;) {
    const next = (await keptCaptures()).find(
      (each) => goes(each) && (each.kind === "text") === (lane === "texts"),
    );
    if (!next) return null;
    if (!navigator.onLine) return "offline";
    const why = await sendOne(next);
    if (why) return why;
  }
}

const turns: Record<Lane, Promise<unknown>> = {
  texts: Promise.resolve(),
  files: Promise.resolve(),
};

/** One sender at a time, on the whole device where the browser has locks, and on this page always. */
function inTurn(lane: Lane): Promise<Why | null> {
  const locks = (navigator as { locks?: LockManager }).locks;
  const send = () => sendLane(lane);
  const sent = turns[lane].then(() => (locks ? locks.request(`jess-send-${lane}`, send) : send()));
  turns[lane] = sent.catch(() => undefined);
  return sent;
}

/** Send all that waits. Null when nothing is left to go, else why the rest waits. */
export async function sendKept(): Promise<Why | null> {
  const [texts, files] = await Promise.all([inTurn("texts"), inTurn("files")]);
  return texts ?? files;
}

export const SYNC_TAG = "jess-captures";

/** Ask the browser to send what waits once there is a network, the app closed too, where it can (Background Sync). */
export async function askForSync(registration?: ServiceWorkerRegistration): Promise<void> {
  const worker = registration ?? (await navigator.serviceWorker.ready);
  await (worker as { sync?: { register: (tag: string) => Promise<void> } }).sync?.register(
    SYNC_TAG,
  );
}
