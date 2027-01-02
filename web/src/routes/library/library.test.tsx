// Skills and scripts through the app: what their pages say, what you answer to a change that waits, and what you change.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { draft, fakeLibrary, scriptPage, skillPage, WORK } from "@/test/fake-library";
import { fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

const QUOTE = "/brain?open=skills/write-a-quote";
const INVOICE = "/brain?open=scripts/invoice_check";
const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const type = (label: string, value: string) => {
  fireEvent.change(screen.getByRole("textbox", { name: label }), { target: { value } });
};
const heading = (name: string) => screen.findByRole("heading", { name });
const CHANGES = {
  d1: {
    text: { description: "When a client asks for a quote", body: "2. Give one price, with tax" },
    lines: [
      [
        { how: "same" as const, text: "2. Give one price" },
        { how: "new" as const, text: ", with tax" },
      ],
    ],
    more: 0,
    stays: [],
  },
};

it("opens a skill from the tree, and keeps its file behind its own button", async () => {
  fakeLibrary({
    skills: [
      skillPage({
        example: {
          given: "The October quote",
          answers: [{ asks: "Is the price the same?", must_be: true }],
          passed: true,
        },
        routines: [{ routine: "quotes", name: "Prepare quotes" }],
      }),
    ],
  });
  renderAt("/brain");
  const tree = await screen.findByRole("navigation", { name: "Files" });
  fireEvent.click(await within(tree).findByRole("button", { name: "Write a quote" }));
  await heading("Write a quote");
  expect(screen.getByText(/^Skill, used 11 times, went wrong twice/)).toBeVisible();
  const checked = screen.getByRole("region", { name: "Checked against" });
  expect(checked).toHaveTextContent("Is the price the same? It must be: yes.Passes");
  expect(screen.getByRole("link", { name: "Prepare quotes" })).toHaveAttribute(
    "href",
    expect.stringContaining("/automations?open=routine"),
  );
  expect(screen.queryByText(/name: write-a-quote/)).toBeNull();
  press("File");
  expect(screen.getByText(/name: write-a-quote/)).toBeVisible();
});

it("asks about a change to a skill in words, and brings it back when its use is undone", async () => {
  const waiting = draft({ from_outside: true });
  const library = fakeLibrary({ skills: [skillPage()], drafts: [waiting], changes: CHANGES });
  renderAt(QUOTE);
  const card = await screen.findByRole("region", { name: "One change waits for you" });
  expect(card).toHaveTextContent("I learned this from someone else's words, so I ask first.");
  expect((await within(card).findByText(", with tax")).tagName).toBe("INS");
  press("Use it");
  await waitFor(() => {
    expect(card).not.toBeInTheDocument();
  });
  expect(library.writes[0]?.[0]).toBe("POST /api/library/drafts/d1/use");
  library.drafts = [waiting];
  fireEvent.click(await screen.findByRole("button", { name: /^Undo/ }));
  await screen.findByRole("region", { name: "One change waits for you" });
});

it("uses a change to a skill as you edited it", async () => {
  const library = fakeLibrary({ skills: [skillPage()], drafts: [draft()], changes: CHANGES });
  renderAt(QUOTE);
  const card = await screen.findByRole("region", { name: "One change waits for you" });
  fireEvent.click(await within(card).findByRole("button", { name: "Edit" }));
  type("How I do it, in Markdown", "2. Give one price, with and without tax");
  press("Use it");
  await waitFor(() => {
    expect(library.writes).toEqual([
      [
        "POST /api/library/drafts/d1/use",
        {
          text: {
            description: "When a client asks for a quote",
            body: "2. Give one price, with and without tax",
          },
        },
      ],
    ]);
  });
});

it("says what an update brings to your version and what stays yours", async () => {
  const changes = {
    d1: { ...CHANGES.d1, stays: [{ text: "Start from your green.", wanted: "Ask each time" }] },
  };
  const library = fakeLibrary({
    skills: [skillPage({ shipped: true, yours: true })],
    drafts: [draft({ of_release: true, why: "" })],
    changes,
  });
  renderAt(QUOTE);
  const card = await screen.findByRole("region", {
    name: "You and the update changed the same line",
  });
  await waitFor(() => {
    expect(card).toHaveTextContent("New2. Give one price, with tax");
  });
  expect(card).toHaveTextContent(
    "Stays yoursStart from your green. The update wanted: “Ask each time”",
  );
  press("Keep mine as it was");
  await waitFor(() => {
    expect(library.writes[0]?.[0]).toBe("POST /api/library/drafts/d1/drop");
  });
});

const LAST = {
  kind: "script",
  names: ["invoice_check"],
  source: "upkeep",
  why: "You asked twice about an invoice",
  different: "I tell you earlier",
  before: "A week before <b>it</b> is due",
  after: "Two weeks before",
  change_set_id: "c9",
  at: "2026-12-12T10:00:00Z",
  can_undo: true,
  with_others: true,
} as const;

it("says what it last changed by itself, before and after, with Undo", async () => {
  const undone = vi.fn(() =>
    Response.json({ change_set_id: "u1", summary: "Undid it", value: null }),
  );
  const held = { scripts: [scriptPage({ last_change: { ...LAST, names: [...LAST.names] } })] };
  fakeLibrary(held, { "POST /api/activity/c9/undo": undone });
  renderAt("/brain?open=scripts/invoice_check");
  const card = await screen.findByRole("region", { name: /^I changed this/ });
  expect(card).toHaveTextContent("BeforeA week before <b>it</b> is dueNowTwo weeks before");
  expect(card).toHaveTextContent("Undo takes back everything I changed with it.");
  fireEvent.click(within(card).getByRole("button", { name: "Undo" }));
  await waitFor(() => {
    expect(undone).toHaveBeenCalledOnce();
  });
});

it("shows a new script that waits by its card alone, without code", async () => {
  fakeLibrary({ drafts: [draft({ kind: "script", names: ["parcel_tracker"], paths: [] })] });
  renderAt("/brain?open=scripts/parcel_tracker");
  const card = await screen.findByRole("region", { name: "A new script waits for you" });
  expect(card).toHaveTextContent("Now€480");
  expect(within(card).queryByRole("button", { name: "Edit" })).toBeNull();
});

it("shows what a skill or a script says as text: no HTML, and no link that runs code", async () => {
  const evil = '<img src=x onerror="alert(1)"> [Open](javascript:alert(1))';
  fakeLibrary({
    skills: [skillPage({ text: { description: evil, body: evil } })],
    scripts: [scriptPage({ description: evil, code: evil })],
    drafts: [
      draft({ why: evil, different: evil }),
      draft({ id: "d2", kind: "script", names: ["invoice_check"], after: evil }),
    ],
    changes: { d1: { ...CHANGES.d1, lines: [[{ how: "new", text: evil }]] } },
  });
  const { container, router } = renderAt(QUOTE);
  const inert = () => {
    expect(container.querySelector("img, [onerror], a[href^='javascript' i]")).toBeNull();
  };
  await heading("Write a quote");
  expect((await screen.findAllByText(/<img src=x/)).length).toBeGreaterThan(2);
  inert();
  await router.navigate({ to: "/brain", search: { open: "scripts/invoice_check" } });
  await heading("Invoice check");
  inert();
  press("Code");
  inert();
});

it("keeps a script saved with an error, and says the last one that passed goes on", async () => {
  const library = fakeLibrary(
    { scripts: [scriptPage()] },
    {
      "PUT /api/library/scripts/*": (_, { body }) => {
        const { code, tests } = body as { code: string; tests: string };
        const page = scriptPage({
          edit: { code, tests, problem: "SyntaxError: line 1" },
          versions: [{ id: "h2", at: "2026-12-12T10:00:00Z", summary: "Changed it" }],
        });
        library.pages.set("scripts/invoice_check", page);
        return Response.json({ change_set_id: "c1", summary: "Changed it", value: page });
      },
    },
  );
  renderAt(INVOICE);
  await heading("Invoice check");
  press("Edit");
  type("Code", "def broken(");
  press("Save");
  const card = await screen.findByRole("region", { name: "Your change isn't in use" });
  expect(card).toHaveTextContent("The last one that passed goes on running.");
  expect(screen.queryByText(/SyntaxError/)).toBeNull();
  press("see what went wrong");
  expect(screen.getByText(/SyntaxError/)).toBeVisible();
  expect(screen.getByText(/def check_invoices/)).toBeVisible();
  // The newest version isn't the one in use
  press("History");
  expect(screen.queryByText(/This is the one in use/)).toBeNull();
  press("Edit");
  expect(screen.getByRole("textbox", { name: "Code" })).toHaveValue("def broken(");
});

it("doesn't say that a script's checks failed before they ran", async () => {
  const edit = { code: "def mine(): ...", tests: "", problem: null };
  fakeLibrary({ scripts: [scriptPage({ edit })] });
  renderAt(INVOICE);
  const card = await screen.findByRole("region", { name: "Your change isn't in use" });
  expect(card).toHaveTextContent("It hasn't been checked yet.");
  expect(within(card).queryByRole("button")).toBeNull();
});

it("keeps what you typed when the skill changed meanwhile, and saves it over only when told", async () => {
  const sent: unknown[] = [];
  const library = fakeLibrary(
    { skills: [skillPage()] },
    {
      "PUT /api/library/skills/*": (_, { body }) => {
        sent.push((body as { version: string }).version);
        if (sent.length === 1) {
          library.pages.set("skills/write-a-quote", skillPage({ version: "v2" }));
          return Response.json({ error: "changed_meanwhile" }, { status: 409 });
        }
        if (sent.length === 2) return Response.json({ error: "updating" }, { status: 503 });
        return Response.json({ change_set_id: "c1", summary: "Changed it", value: skillPage() });
      },
    },
  );
  renderAt(QUOTE);
  await heading("Write a quote");
  press("Edit");
  type("How I do it, in Markdown", "Mine");
  press("Save");
  await screen.findByRole("alert");
  expect(screen.getByRole("textbox", { name: "How I do it, in Markdown" })).toHaveValue("Mine");
  press("Save mine in its place");
  await screen.findByText(/^I'm updating/);
  press("Save mine in its place");
  await screen.findByRole("button", { name: "History" });
  expect(sent).toEqual(["v1", "v2", "v2"]);
});

it("pins, limits to a space and goes back from the page's menu", async () => {
  const versions = [
    { id: "h2", at: "2026-12-12T10:00:00Z", summary: "Shortened it" },
    { id: "h1", at: "2026-12-01T10:00:00Z", summary: "Wrote it" },
  ];
  const library = fakeLibrary({ skills: [skillPage({ versions })] });
  renderAt(QUOTE);
  await heading("Write a quote");
  press("More");
  expect(screen.getByRole("menuitem", { name: "Pin" })).toHaveFocus();
  fireEvent.click(screen.getByRole("menuitem", { name: "Pin" }));
  await screen.findByText("Pinned.");
  press("More");
  fireEvent.click(screen.getByRole("menuitemradio", { name: "Only for Work" }));
  await screen.findByText("Pinned. Only for Work.");
  press("More");
  fireEvent.click(screen.getByRole("menuitem", { name: "Go back to an earlier version" }));
  expect(await heading("History")).toHaveFocus();
  // The version there is has nothing to go back to
  expect(screen.getAllByRole("button", { name: /^Go back to this/ })).toHaveLength(1);
  press(/^Go back to this: Wrote it/);
  await waitFor(() => {
    expect(library.writes).toEqual([
      ["PUT /api/library/skills/write-a-quote/pinned", { pinned: true }],
      ["PUT /api/library/skills/write-a-quote/space", { space_id: WORK.id }],
      ["POST /api/library/skills/write-a-quote/go-back", { id: "h1" }],
    ]);
  });
});
