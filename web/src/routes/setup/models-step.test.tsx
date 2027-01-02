import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeModels, MODELS, PICKED } from "@/test/fake-models";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { secret } from "@/test/fake-settings";

const KEY = "or-typed-5b1d";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

async function check() {
  fireEvent.change(await screen.findByLabelText("Key"), { target: { value: KEY } });
  press("Check the key");
}

async function missing(): Promise<HTMLElement> {
  const heading = await screen.findByRole("heading", { name: "Something is missing" });
  const section = heading.closest("section");
  if (!section) throw new Error("The heading is in no section");
  return section;
}

it("takes the key, then two models with their prices and the limit, and goes on", async () => {
  const models = fakeModels();
  fakeOnboarding({ models });
  const { router, queryClient } = renderAt("/setup/models");
  await check();

  // Neither can be left out here: Skip is for that
  fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
  expect(screen.getByText("Pick a main and a cheap model first.")).toBeInTheDocument();

  press("Pick: Main model");
  const main = screen.getByRole("group", { name: "Main model" });
  // $3 and $15 for a million of what providers count, which is 750,000 words
  expect(within(main).getByRole("button", { name: /Cedar Large/ })).toHaveTextContent(
    "About $4 per million words read, $20 written",
  );
  // It can't call Jess's functions, which talking and planning need
  expect(within(main).queryByRole("button", { name: /Cedar Tiny/ })).toBeNull();
  fireEvent.click(within(main).getByRole("button", { name: /Cedar Large/ }));
  await screen.findByRole("button", { name: "Change: Main model" });

  press("Pick: Cheap model");
  const cheap = screen.getByRole("group", { name: "Cheap model" });
  fireEvent.change(within(cheap).getByRole("searchbox"), { target: { value: "tiny" } });
  expect(within(cheap).queryByRole("button", { name: /Cedar Small/ })).toBeNull();
  fireEvent.click(within(cheap).getByRole("button", { name: /Cedar Tiny.*Free/ }));
  await screen.findByRole("button", { name: "Change: Cheap model" });

  press("Spending limit: $20 a month");
  fireEvent.change(screen.getByLabelText("Most per month, in dollars"), {
    target: { value: "some" },
  });
  press("Save");
  // It stays open, saying why
  expect(await screen.findByRole("alert")).toHaveTextContent("Type an amount in dollars");
  fireEvent.change(screen.getByLabelText("Most per month, in dollars"), {
    target: { value: "12,50" },
  });
  press("Save");
  expect(
    await screen.findByRole("button", { name: "Spending limit: $12.50 a month" }),
  ).toBeInTheDocument();

  // Left out, which doesn't hold you back
  expect(screen.getByRole("button", { name: "Pick: Brain search" })).toBeInTheDocument();
  press("Continue");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/help");
  });
  expect(models.writes).toEqual([
    ["PATCH /api/models/roles", { main: { place: "openrouter", model: "cedar/large" } }],
    ["PATCH /api/models/roles", { cheap: { place: "openrouter", model: "cedar/tiny" } }],
    ["PUT /api/costs/limits", { target: {}, amount: 12.5 }],
  ]);
  expect(models.keys).toEqual([KEY]);
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(KEY);
});

it.each([
  ["key_refused", "OpenRouter doesn't know this key", "/settings/keys"],
  ["no_credit", "Your OpenRouter account has no credit left", "/settings/credits"],
  ["key_limit_reached", "This key has used all of its own limit", "/settings/keys"],
])("names what is missing for %s, with where to fix it", async (refusal, words, address) => {
  fakeOnboarding({ models: fakeModels({ refusals: [refusal] }) });
  renderAt("/setup/models");
  await check();

  const section = await missing();
  expect(within(section).getAllByText(words, { exact: false })).toHaveLength(1);
  expect(within(section).getByRole("link").getAttribute("href")).toContain(address);
});

it("checks a saved key again without typing it, once credit is added", async () => {
  const models = fakeModels({ refusals: ["no_credit"] });
  fakeOnboarding({ models });
  renderAt("/setup/models");
  await check();
  await missing();

  expect(screen.getByRole("button", { name: "Replace Key" })).toBeInTheDocument();
  press("Check the key");
  expect(await screen.findByRole("heading", { name: "The key works" })).toBeInTheDocument();
  expect(models.keys).toEqual([KEY]);
});

it("never says a saved key works before checking it, such as one refused before you came back", async () => {
  const held = { secrets: [secret("or", "OpenRouter key")], list: MODELS, choices: PICKED };
  const models = fakeModels({ ...held, refusals: ["no_credit"] });
  fakeOnboarding({ models });
  const first = renderAt("/setup/models");
  fireEvent.click(await screen.findByRole("button", { name: "Replace Key" }));
  await check();
  await missing();
  first.unmount();

  renderAt("/setup/models");
  expect(await screen.findByRole("button", { name: "Replace Key" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "The key works" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Continue" })).toBeNull();
  press("Check the key");
  expect(await screen.findByRole("heading", { name: "The key works" })).toBeInTheDocument();
});
