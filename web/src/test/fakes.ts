// Stand-ins for what jsdom lacks or the tests must not reach: the API, and the live stream's EventSource.

import { vi } from "vitest";

export interface Sent {
  method: string;
  headers: Headers;
  /** The JSON body, parsed; any other, as its text. */
  body: unknown;
}

export type Answer = (url: URL, sent: Sent) => Response | Promise<Response>;

/** A JSON body parsed, any other as its text, such as a file uploaded as it is. */
function parsed(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** The answer whose path has `*` for each segment that differs, if any. */
function wildcard(answers: Record<string, Answer>, method: string, url: URL): Answer | undefined {
  const parts = url.pathname.split("/");
  const found = Object.keys(answers).find((pattern) => {
    const [verb, path = ""] = pattern.split(" ");
    const wanted = path.split("/");
    return (
      verb === method &&
      wanted.length === parts.length &&
      wanted.every((part, i) => part === "*" || part === parts[i])
    );
  });
  return found === undefined ? undefined : answers[found];
}

/** An upload, answered as `fetch` answers it: half of it has gone while the answer waits. */
function uploading(fetch: (input: string, init: RequestInit) => Promise<Response>) {
  return class extends EventTarget {
    readonly upload = new EventTarget();
    private readonly headers: Record<string, string> = {};
    private method = "POST";
    private address = "";
    private answer = new Response(null);
    status = 0;
    responseText = "";
    open(method: string, address: string) {
      this.method = method;
      this.address = address;
    }
    setRequestHeader(name: string, value: string) {
      this.headers[name] = value;
    }
    getResponseHeader = (name: string) => this.answer.headers.get(name);
    abort() {
      this.end("abort");
    }
    send(body: ArrayBuffer | Uint8Array<ArrayBuffer>) {
      const total = body.byteLength;
      this.upload.dispatchEvent(new ProgressEvent("progress", { loaded: total / 2, total }));
      const init = { method: this.method, headers: this.headers, body };
      void fetch(this.address, init)
        .then(async (answer) => {
          this.answer = answer;
          this.status = answer.status;
          this.responseText = await answer.text();
          this.end("load");
        })
        .catch(() => {
          this.end("error");
        });
    }
    private end(how: string) {
      this.dispatchEvent(new Event(how));
      this.dispatchEvent(new Event("loadend"));
    }
  };
}

/**
 * The API's answers by "METHOD /path", query left out, a `*` standing for any one segment; anything else is a 404.
 * Returns the fetch mock.
 */
export function serve(answers: Record<string, Answer>) {
  const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request =
      input instanceof Request ? input : new Request(new URL(input, location.origin), init);
    const url = new URL(request.url);
    const answer =
      answers[`${request.method} ${url.pathname}`] ?? wildcard(answers, request.method, url);
    const text = request.method === "GET" ? "" : await request.text();
    const body: unknown = text ? parsed(text) : undefined;
    return answer
      ? answer(url, { method: request.method, headers: request.headers, body })
      : new Response(null, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("XMLHttpRequest", uploading(fetch));
  return fetch;
}

/** A promise the test resolves, for an answer that comes when the test says. */
export function held() {
  let release: () => void = () => undefined;
  const until = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { until, release };
}

/** An EventSource the test drives: `emit` sends a message, `refuse` closes it as a refused stream does. */
export class FakeEventSource extends EventTarget {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;
  static opened: FakeEventSource[] = [];
  readyState = FakeEventSource.OPEN;

  constructor(readonly url: string) {
    super();
    FakeEventSource.opened.push(this);
  }

  static latest(): FakeEventSource {
    const source = FakeEventSource.opened.at(-1);
    if (!source) throw new Error("No stream was opened");
    return source;
  }

  emit(type: string, data: unknown = {}) {
    this.dispatchEvent(new MessageEvent(type, { data: JSON.stringify(data) }));
  }

  refuse() {
    this.readyState = FakeEventSource.CLOSED;
    this.dispatchEvent(new Event("error"));
  }

  close() {
    this.readyState = FakeEventSource.CLOSED;
  }
}

export function fakeEventSource() {
  FakeEventSource.opened = [];
  vi.stubGlobal("EventSource", FakeEventSource);
}
