// What a journey does at the fake OpenRouter (tests/fake_openrouter_server.py): what the models say next. All invented.

import type { APIRequestContext, Page } from "@playwright/test";

import { saveSecret } from "./connect";
import { write } from "./journey";
import { MODELS } from "./stack";

// The fake one's (tests/fake_openrouter.py)
const KEY = "sk-or-v1-7c0f5e21";
const MAIN = { place: "openrouter", model: "cedar/large" };
const CHEAP = { place: "openrouter", model: "cedar/small" };

/** One answer of a model: words, or a tool it calls. `held`: it begins, and ends once released. */
type Reply = ({ says: string } | { calls: string; arguments?: object }) & { held?: boolean };

export class Models {
  private readonly request: APIRequestContext;

  constructor(request: APIRequestContext) {
    this.request = request;
  }

  reset = () => this.tell("reset");
  /** What the next calls answer, in order. A call with nothing left to say fails. */
  next = (...replies: Reply[]) => this.tell("replies", replies);
  /** What is said in the next recordings, in order. One with nothing left to hear fails. */
  hears = (...said: string[]) => this.tell("said", said);
  /** Whether a model was given these words to read, by any call so far. */
  wasTold = async (words: string): Promise<boolean> => {
    const answer = await this.request.get(`${MODELS}/control/asked`);
    return ((await answer.json()) as string[]).some((call) => call.includes(words));
  };
  /** The replies held end. */
  release = () => this.tell("release");
  /** The key saved and tested, then the main and the cheap model picked. */
  setUp = async (jess: Page): Promise<void> => {
    await saveSecret(jess, "/api/models/places/openrouter/fields", KEY);
    await write(jess, "POST", "/api/models/places/openrouter/test");
    await write(jess, "PATCH", "/api/models/roles", { main: MAIN, cheap: CHEAP });
  };

  private async tell(path: string, data?: object): Promise<void> {
    const answer = await this.request.post(`${MODELS}/control/${path}`, { ...(data && { data }) });
    if (!answer.ok())
      throw new Error(`The fake OpenRouter refused ${path}: ${await answer.text()}`);
  }
}
