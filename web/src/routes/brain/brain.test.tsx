// The Brain through the app: what a page says and how it is known, what you change in it, and what a search asks.

import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { CONTOSO, CORE, fact, fakeBrain, page } from "@/test/fake-brain";
import { fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

const HEADER = "---\ntype: company\n---\n";
const MOVES = "Their office moves in March";
const contoso = () =>
  page(CONTOSO, {
    text: `${HEADER}A client since October. Write to [[Marta]].`,
    facts: [
      fact("Pays late", "inferred", "4 invoices"),
      fact(MOVES, "claimed", "an email from Marta"),
      fact("They sell boilers", "stated"),
    ],
    links: [{ name: "Marta", path: "notes/Marta.md" }],
    history: ["First quote sent, 2026-10-20"],
  });
const at = (path: string) => renderAt(`/brain?open=${encodeURIComponent(path)}`);
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const write = (label: string, value: string) => {
  fireEvent.change(screen.getByRole("textbox", { name: label }), { target: { value } });
};
const factLine = (text: string) => screen.getByText(text).closest(".line");

it("shows how each fact is known, and a confirmed one as yours at once, until Undo", async () => {
  const brain = fakeBrain([contoso()]);
  at(CONTOSO);
  const facts = await screen.findByRole("region", { name: "Facts" });
  expect(factLine(MOVES)).toHaveTextContent("An email from Marta says so,");
  expect(factLine("Pays late")).toHaveTextContent("Worked out from 4 invoices");
  // What you said has nothing to confirm
  expect(within(facts).getAllByRole("button", { name: /^Confirm/ })).toHaveLength(2);
  // Its day is a note, as the locale writes it
  expect(factLine("First quote sent")).toHaveTextContent(/^First quote sent10\/20\/26$/);

  press(`Confirm: ${MOVES}`);
  await waitFor(() => {
    expect(factLine(MOVES)).toHaveTextContent("You said so,");
  });
  brain.pages.set(CONTOSO, contoso());
  fireEvent.click(await screen.findByRole("button", { name: /^Undo/ }));
  await waitFor(() => {
    expect(factLine(MOVES)).toHaveTextContent("An email from Marta says so");
  });

  press("Delete: Pays late");
  await waitFor(() => {
    expect(screen.queryByText("Pays late")).toBeNull();
  });
});

const twoDisagree = () =>
  page(CONTOSO, {
    facts: [
      fact("Opens at nine", "stated"),
      fact("Opens at ten", "claimed", "an email from Marta"),
    ],
    conflicts: [
      {
        id: "c1",
        facts: [
          fact("Opens at nine", "stated"),
          fact("Opens at ten", "claimed", "an email from Marta"),
        ],
      },
    ],
  });

it("asks which of two facts is right at the top of their page, and keeps the one you choose", async () => {
  fakeBrain([twoDisagree()]);
  at(CONTOSO);
  const card = await screen.findByRole("region", { name: "Which is right?" });
  const facts = screen.getByRole("region", { name: "Facts" });
  expect(card.compareDocumentPosition(facts)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  const names = within(card)
    .getAllByRole("button")
    .map((each) => each.textContent);
  expect(names).toEqual([
    expect.stringMatching(/^Opens at nineYou said so, /),
    expect.stringMatching(/^Opens at tenAn email from Marta says so, /),
    "Both",
    "Leave it",
  ]);

  fireEvent.click(within(card).getByRole("button", { name: /^Opens at ten/ }));
  await waitFor(() => {
    expect(screen.queryByRole("region", { name: "Which is right?" })).toBeNull();
  });
  expect(screen.queryByText("Opens at nine")).toBeNull();
  expect(factLine("Opens at ten")).toHaveTextContent("You said so,");
  await screen.findByRole("button", { name: /^Undo/ });
});

it("leaves both facts as they are when you dismiss the question, and asks again when it was refused", async () => {
  const brain = fakeBrain([twoDisagree()]);
  at(CONTOSO);
  await screen.findByRole("region", { name: "Which is right?" });
  brain.pages.set(CONTOSO, { ...twoDisagree(), conflicts: [] });
  press("Both");
  await screen.findByText("This was answered already, or the page changed since.");
  brain.pages.set(CONTOSO, twoDisagree());
  cleanup();

  at(CONTOSO);
  await screen.findByRole("region", { name: "Which is right?" });
  press("Leave it");
  await waitFor(() => {
    expect(screen.queryByRole("region", { name: "Which is right?" })).toBeNull();
  });
  expect(factLine("Opens at nine")).toHaveTextContent("You said so,");
  expect(factLine("Opens at ten")).toHaveTextContent("An email from Marta says so,");
});

it("never makes HTML or a link that runs code of a page, a fact or a passage", async () => {
  const hostile =
    'zebra <img src=x onerror="window.hacked = 1"> [run](javascript:window.hacked=1) [[javascript:x]]';
  fakeBrain([page(CONTOSO, { text: hostile, facts: [fact(hostile, "claimed", "<b>a mail</b>")] })]);
  const { container } = at(CONTOSO);
  await screen.findByRole("region", { name: "Facts" });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "zebra" } });
  await screen.findByRole("heading", { name: "1 file" });
  expect(container.querySelectorAll(".pane img, .pane script, .pane [onerror]")).toHaveLength(0);
  expect(container.querySelectorAll('a[href^="javascript:"]')).toHaveLength(0);
});

it("saves the text without showing its header, which the file keeps", async () => {
  const brain = fakeBrain([contoso()]);
  at(CONTOSO);
  await screen.findByRole("link", { name: "Marta" });
  press("Edit");
  expect(screen.getByRole("textbox", { name: "Contoso, in Markdown" })).toHaveValue(
    "A client since October. Write to [[Marta]].",
  );
  write("Contoso, in Markdown", "A client no more.");
  press("Save");
  await screen.findByText("A client no more.");
  expect(brain.writes).toEqual([
    [
      "PUT /api/brain/page",
      { path: CONTOSO, text: `${HEADER}A client no more.`, base_version: "v1" },
    ],
  ]);
});

it("shows both texts when the page changed meanwhile, and saves the one you keep", async () => {
  const brain = fakeBrain([contoso()]);
  at(CONTOSO);
  await screen.findByRole("link", { name: "Marta" });
  press("Edit");
  write("Contoso, in Markdown", "Mine");
  brain.pages.set(CONTOSO, { ...contoso(), text: `${HEADER}Theirs`, version: "v2" });
  press("Save");
  expect(await screen.findByRole("group", { name: "Yours" })).toHaveTextContent("Mine");
  expect(screen.getByRole("group", { name: "Saved since" })).toHaveTextContent("Theirs");
  press("Edit both together");
  expect(screen.getByRole("textbox", { name: "Contoso, in Markdown" })).toHaveValue(
    "Mine\n\nTheirs",
  );
  press("Save");
  await waitFor(() => {
    expect(brain.pages.get(CONTOSO)?.text).toBe(`${HEADER}Mine\n\nTheirs`);
  });
});

it("says how full the core facts are, and by how much a save is over", async () => {
  const brain = fakeBrain([]);
  renderAt("/brain");
  expect(await screen.findByRole("meter")).toHaveAttribute("aria-valuenow", "25");
  const linked = screen.getByRole("group", { name: "Linked" });
  expect(within(linked).getByRole("link")).toHaveTextContent("How to work with meAlways in mind");
  press("Edit");
  write("Core facts, in Markdown", "a".repeat(2012));
  press("Save");
  await screen.findByText(/12 characters too long/);
  expect(screen.getByRole("textbox", { name: "Core facts, in Markdown" })).toHaveValue(
    "a".repeat(2012),
  );
  expect(brain.pages.get(CORE)?.version).toBe("v1");
});

it("finds files while you type, and asks only on Enter, naming the files read", async () => {
  const brain = fakeBrain([
    page("notes/Bank.md", { text: "The bank offers 3.1%" }),
    page("notes/Fees.md", { text: "The bank has fees" }),
  ]);
  brain.answer = {
    answer: "It offers **3.1%**.",
    files: [{ path: "notes/Bank.md", name: "Bank", kind: "note" }],
    confidence: "claimed",
    source: "the bank",
    left_out: false,
  };
  const { router } = renderAt("/brain");
  const field = await screen.findByRole("searchbox", { name: "Ask or search" });
  fireEvent.change(field, { target: { value: "bank" } });
  await screen.findByRole("heading", { name: "2 files" });
  // No search model: how to find more
  await screen.findByRole("button", { name: "Pick a model" });
  expect(brain.asked).toEqual([]);

  fireEvent.submit(field);
  await screen.findByText("The bank says so. You haven't confirmed it.");
  expect(brain.asked).toEqual(["bank"]);
  expect(screen.getByRole("heading", { name: "1 file" })).toBeInTheDocument();
  fireEvent.click(
    within(screen.getByRole("region", { name: "Files found" })).getByRole("button", {
      name: /Bank/,
    }),
  );
  await waitFor(() => {
    expect(router.state.location.search).toEqual({ open: "notes/Bank.md" });
  });
});

it.each([
  ["stated", "You said so."],
  [null, "I can't tell how sure this is. Check the files it came from."],
] as const)("tells how sure an answer is when it is %s", async (confidence, words) => {
  const brain = fakeBrain([page("notes/Bank.md", { text: "The bank offers 3.1%" })]);
  const files = [{ path: "notes/Bank.md", name: "Bank", kind: "note" as const }];
  brain.answer = { answer: "It offers 3.1%.", files, confidence, source: null, left_out: false };
  renderAt("/brain");
  const field = await screen.findByRole("searchbox", { name: "Ask or search" });
  fireEvent.change(field, { target: { value: "bank" } });
  fireEvent.submit(field);
  await screen.findByText(words);
  if (confidence === null) expect(screen.queryByText("You said so.")).toBeNull();
});

it("says so when no file has the answer", async () => {
  const brain = fakeBrain([]);
  brain.answer = { answer: null, files: [], confidence: null, source: null, left_out: false };
  renderAt("/brain");
  const field = await screen.findByRole("searchbox", { name: "Ask or search" });
  fireEvent.change(field, { target: { value: "bank" } });
  fireEvent.submit(field);
  await screen.findByText("None of your files has it.");
});

it("adds a page and opens it", async () => {
  const brain = fakeBrain([]);
  const { router } = renderAt("/brain?open=new");
  await screen.findByRole("heading", { name: "New page" });
  write("Name", "Boiler prices");
  write("What you know, in Markdown", "About 3,000");
  press("Person");
  press("Add");
  await screen.findByRole("heading", { name: "Boiler prices", level: 1 });
  expect(router.state.location.search).toEqual({ open: "notes/Boiler prices.md" });
  expect(brain.writes[0]?.[1]).toEqual({
    name: "Boiler prices",
    kind: "person",
    text: "About 3,000",
  });
});

it("opens a chat that knows the page", async () => {
  const sent: unknown[] = [];
  fakeBrain([contoso()], {
    "GET /api/chats": () => Response.json({ chats: [], next_offset: null }),
    "GET /api/models": () => Response.json([]),
    "POST /api/chats": (_, { body }) => {
      sent.push(body);
      return Response.json({ error: "might_be_a_key" }, { status: 409 });
    },
  });
  at(CONTOSO);
  fireEvent.click(await screen.findByRole("link", { name: "tell me" }));
  await screen.findByRole("heading", { name: "What should I know about Contoso?" });
  const field = screen.getByRole("textbox", { name: "Message Jess" });
  fireEvent.change(field, { target: { value: "They moved" } });
  fireEvent.submit(field);
  await waitFor(() => {
    expect(sent).toEqual([expect.objectContaining({ text: "They moved", page: CONTOSO })]);
  });
});
