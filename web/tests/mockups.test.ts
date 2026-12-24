// The mockups page draws every screen and state. Its scripts are plain files sharing one scope, which no build or type
// check reads: a missing name only shows in the console (scripts/design_system.py builds the page).
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { Linter } from "eslint";
import globals from "globals";
import { afterEach, expect, it } from "vitest";

const page = readFileSync(join(import.meta.dirname, "../design/mockups.html"), "utf8");

afterEach(() => {
  document.body.replaceChildren();
});

/** What the page asks of a browser and jsdom doesn't have, all of it about layout and motion. */
function addMissing(view: Window & typeof globalThis): void {
  const animation = () => ({ finished: Promise.resolve() });
  Object.assign(view, { matchMedia: () => ({ matches: true }) });
  Object.assign(view.document, { fonts: { ready: Promise.resolve() } });
  Object.assign(view.Element.prototype, { animate: animation, getTotalLength: () => 0 });
  Object.assign(view.Range.prototype, { getClientRects: () => [] });
}

it("runs its scripts and draws every state of every screen without an error", async () => {
  const frame = document.body.appendChild(document.createElement("iframe"));
  const view = frame.contentWindow as Window & typeof globalThis;
  const errors: string[] = [];
  // Opening the document drops the listeners of its window, so they come after
  view.document.open();
  view.addEventListener("error", (event) => {
    event.preventDefault();
    errors.push(event.message);
  });
  addMissing(view);
  // Parsed as a browser does: each script runs on its own, in the page's order. Without the styles, which jsdom has no
  // layout for and would match against every element
  // eslint-disable-next-line @typescript-eslint/no-deprecated -- the one way to parse a page into a frame made ready
  view.document.write(page.replace(/<style>[\s\S]*?<\/style>/, ""));
  view.document.close();
  // The page draws its first screen once its fonts are ready
  await view.document.fonts.ready;
  expect(errors).toEqual([]);

  const drawn = view.eval(`SCREENS.flatMap(({ id, states = [undefined] }) => states.map(state => {
    try { show(id, state); return { id, state }; } catch (error) { return { id, state, error: String(error) }; }
  }))`) as { id: string; state?: string; error?: string }[];
  expect(drawn).toContainEqual({ id: "today", state: "Morning" });
  expect(drawn.filter(({ error }) => error)).toEqual([]);
  expect(errors).toEqual([]);
  // Some 130 states, each parsed for the computer and the phone: seconds of work, not a wait
}, 60_000);

it("uses no name that isn't defined, in what runs on a click or a timer too", () => {
  // Every script as one, since they share their names, with the rest of the page left blank to keep its line numbers
  const code = page
    .split(/(?<=<script>)|(?=<\/script>)/)
    .map((part, i) => (i % 2 ? part : part.replace(/.+/g, "")))
    .join("");
  const messages = new Linter().verify(code, {
    languageOptions: { sourceType: "script", globals: globals.browser },
    rules: { "no-undef": "error" },
  });
  expect(messages.map(({ line, message }) => `mockups.html:${String(line)} ${message}`)).toEqual(
    [],
  );
});
