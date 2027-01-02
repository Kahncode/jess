import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { type Answer, fakeEventSource } from "@/test/fakes";
import { fakeModels, modelAnswers, MODELS, PICKED } from "@/test/fake-models";
import { service, tool } from "@/test/fake-services";
import { fakeSettings, space } from "@/test/fake-settings";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const line = (kind: string, key: string, name: string, cost: number) =>
  ({ kind, key, name, cost, calls: 1 }) as never;

function show(held: Parameters<typeof fakeModels>[0] = {}, more: Record<string, Answer> = {}) {
  const models = fakeModels({
    list: MODELS,
    choices: PICKED,
    used: 13.2,
    breakdown: {
      by_use: [],
      by_space: [line("space", "w", "Work", 8.4)],
      by_model: [line("model", "cedar/large", "Cedar Large", 9.2)],
    },
    limits: [{ target: { project_id: "p1" }, name: "Workshop", amount: 5, used: 1.9, level: "ok" }],
    ...held,
  });
  const settings = fakeSettings({ spaces: [space("w", "Work")] }, undefined, {
    ...modelAnswers(models),
    ...more,
  });
  return { models, settings, ...renderAt("/settings/tools-and-models") };
}

const lineOf = (text: string) => {
  const found = screen.getByText(text).closest<HTMLElement>(".line");
  if (!found) throw new Error(`${text} is in no line`);
  return found;
};

it("shows each model with its price and what it cost, and gives a job its own", async () => {
  const { models } = show();
  await screen.findByText("$9.20 this month");
  await screen.findAllByText(/Cedar Large · About/);
  expect(lineOf("Main model")).toHaveTextContent(
    /Cedar Large · About \$4 per million words read, \$20 written.*\$9.20 this month/,
  );
  expect(lineOf("Sorting")).toHaveTextContent(/The cheap model. Cedar Small · About \$0.40/);

  fireEvent.click(screen.getByRole("button", { name: "Change: Sorting", hidden: true }));
  const picker = screen.getByRole("group", { name: "Sorting", hidden: true });
  for (const option of picker.querySelectorAll(".opt"))
    expect(option).toHaveTextContent(/per million words read|Free/);
  fireEvent.click(within(picker).getByRole("button", { name: /Cedar Tiny/, hidden: true }));
  await waitFor(() => {
    expect(lineOf("Sorting")).toHaveTextContent("Its own. Cedar Tiny · Free");
  });

  fireEvent.click(screen.getByRole("button", { name: "Change: Sorting", hidden: true }));
  fireEvent.click(screen.getByRole("button", { name: "Back to the cheap model", hidden: true }));
  await waitFor(() => {
    expect(models.writes.at(-1)).toEqual(["PUT /api/models/roles/classifier", { model: null }]);
  });
});

it("shows what turns speech into text with the price of an hour, and gives it another", async () => {
  const { models } = show();
  await screen.findByText(/Cedar Voice · About \$0.10 for an hour of talking/);
  fireEvent.click(screen.getByRole("button", { name: "Change: Speech" }));
  const picker = screen.getByRole("group", { name: "Speech" });
  expect(within(picker).queryByText("Cedar Large")).not.toBeInTheDocument();
  fireEvent.click(within(picker).getByRole("button", { name: /Cedar Scribe.*\$0.40 for an hour/ }));
  await screen.findByText(/Cedar Scribe · About \$0.40/);

  fireEvent.click(screen.getByRole("button", { name: "Change: Speech" }));
  fireEvent.click(screen.getByRole("button", { name: "Back to the cheapest" }));
  await screen.findByText(/Cedar Voice · About/);
  expect(models.writes).toEqual([
    [
      "PUT /api/models/roles/speech_to_text",
      { model: { place: "openrouter", model: "cedar/scribe" } },
    ],
    ["PUT /api/models/roles/speech_to_text", { model: null }],
  ]);
});

it("searches the brain by words alone until you pick a model for it, and again once you leave it out", async () => {
  const { models } = show();
  await screen.findByText(/Without it, by the words in them/);
  fireEvent.click(screen.getByRole("button", { name: "Pick: Brain search" }));
  const picker = screen.getByRole("group", { name: "Brain search" });
  expect(within(picker).queryByText("Cedar Large")).not.toBeInTheDocument();
  fireEvent.click(await within(picker).findByRole("button", { name: /Cedar Find.*\$0.02 per/ }));
  await screen.findByText("Cedar Find · About $0.02 per million words read");

  fireEvent.click(screen.getByRole("button", { name: "Change: Brain search" }));
  fireEvent.click(screen.getByRole("button", { name: "Search by words alone" }));
  await screen.findByText(/Without it, by the words in them/);
  expect(models.writes).toEqual([
    ["PUT /api/models/roles/embeddings", { model: { place: "openrouter", model: "cedar/find" } }],
    ["PUT /api/models/roles/embeddings", { model: null }],
  ]);
});

it("sets, refuses and removes the limits of the month, a space and a project", async () => {
  const { models } = show();
  const work = await screen.findByLabelText("Most a month for Work, in dollars");
  expect(lineOf("Work")).toHaveTextContent("$8.40");
  fireEvent.change(work, { target: { value: "a lot" } });
  fireEvent.blur(work);
  expect(await screen.findByRole("alert")).toHaveTextContent("Type an amount in dollars");
  fireEvent.change(work, { target: { value: "12" } });
  fireEvent.blur(work);
  await waitFor(() => {
    expect(models.writes).toHaveLength(1);
  });

  const project = screen.getByLabelText("Most a month for Workshop, in dollars");
  expect(project).toHaveValue("5");
  fireEvent.change(project, { target: { value: "" } });
  fireEvent.blur(project);
  await waitFor(() => {
    expect(models.writes).toHaveLength(2);
  });

  // The month's own can't be emptied
  const most = screen.getByLabelText("Most per month, in dollars");
  fireEvent.change(most, { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Type an amount in dollars");
  fireEvent.change(most, { target: { value: "30" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("$13.20 of $30")).toBeInTheDocument();
  expect(models.writes).toEqual([
    ["PUT /api/costs/limits", { target: { space_id: "w" }, amount: 12 }],
    ["PUT /api/costs/limits", { target: { project_id: "p1" }, amount: null }],
    ["PUT /api/costs/limits", { target: {}, amount: 30 }],
  ]);
});

it("opens the setup while there is no model", async () => {
  const { router } = show({ list: [], choices: fakeModels().choices });
  fireEvent.click(await screen.findByRole("button", { name: "Set up models" }));
  await waitFor(() => {
    expect(router.state.location.href).toContain("/setup/models?then=");
  });
});

it("reads nothing aloud until you pick a model and its voice, then lets you hear it", async () => {
  const { models } = show();
  await screen.findByText(/Without it, there is no Listen/);
  expect(screen.queryByRole("button", { name: /^Listen/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Pick: Reading aloud" }));
  const picker = screen.getByRole("group", { name: "Reading aloud" });
  fireEvent.click(
    await within(picker).findByRole("button", { name: /Cedar Say.*\$0.02 for a brief/ }),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Tom" }));
  await screen.findByText("Cedar Say, Tom · About $0.02 for a brief");
  expect(screen.getByRole("button", { name: "Listen to this voice" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Change: Reading aloud" }));
  fireEvent.click(screen.getByRole("button", { name: "Read nothing aloud" }));
  await screen.findByText(/Without it, there is no Listen/);
  expect(models.writes).toEqual([
    [
      "PUT /api/models/roles/text_to_speech",
      { model: { place: "openrouter", model: "cedar/say" } },
    ],
    [
      "PUT /api/models/roles/text_to_speech",
      { model: { place: "openrouter", model: "cedar/say" }, voice: "tom" },
    ],
    ["PUT /api/models/roles/text_to_speech", { model: null }],
  ]);
});

it("searches the web by itself until you pick the model provider", async () => {
  const { settings } = show();
  await screen.findByText("I search by myself. Free, no key");
  fireEvent.click(screen.getByRole("button", { name: "Change: Web search" }));
  const picker = screen.getByRole("group", { name: "Web search" });
  fireEvent.click(within(picker).getByRole("button", { name: /Your model provider searches/ }));
  await screen.findByText(/^Your model provider searches. Paid with your key there/);
  expect(screen.queryByRole("group", { name: "Web search" })).toBeNull();
  expect(settings.writes).toEqual([["PATCH /api/settings", { web_search: "provider" }]]);
});

it("searches with the tools you pick of a connection, among those that only read", async () => {
  const tools = [tool("find"), tool("read"), tool("post", { acts: true })];
  let now = service({ name: "Finder", tools });
  const { settings } = show(
    {},
    {
      "GET /api/mcp/servers": () => Response.json([now]),
      "PUT /api/mcp/search": (_, { body }) => {
        settings.writes.push(["search", body]);
        const { tool_ids } = body as { tool_ids: string[] };
        now = { ...now, tools: tools.map((t) => ({ ...t, searches: tool_ids.includes(t.id) })) };
        settings.settings = { ...settings.settings, web_search: "connection" };
        return Response.json({ change_set_id: "c1", value: [now] });
      },
    },
  );
  await screen.findByText("I search by myself. Free, no key");
  fireEvent.click(screen.getByRole("button", { name: "Change: Web search" }));
  fireEvent.click(await screen.findByRole("button", { name: /^Finder searches/ }));
  expect(screen.queryByRole("switch", { name: "Search with post" })).toBeNull();
  fireEvent.click(screen.getByRole("switch", { name: "Search with find" }));
  expect(await screen.findByText(/^Finder searches\. What it costs/)).toBeInTheDocument();
  expect(settings.writes).toEqual([["search", { tool_ids: ["find"] }]]);
});
