// Bringing things over in a chat (features §4b): the files attached, an upload that was cut, and the parts beside it.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { chat, fakeChats } from "@/test/fake-chats";
import { bringing, fakeImports, type FakeImports, part, partCard } from "@/test/fake-imports";
import { fakeEventSource, FakeEventSource } from "@/test/fakes";
import { guessedFrom } from "./source";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const SCRIPTS = part("n", "Scripts", { kind: "scripts", not_yet: true });
const EXPORT = new File(["0123456789"], "notion-export-2026.zip");

function open(
  address: string,
  held: Partial<FakeImports> = {},
  lost?: (state: FakeImports) => Response | null,
) {
  const { state, answers } = fakeImports(held);
  const piece = "PUT /api/imports/*/files/*";
  const take = answers[piece];
  if (lost && take)
    answers[piece] = async (...sent) => {
      const answer = await take(...sent);
      return lost(state) ?? answer;
    };
  const cards = { today: [], this_week: [], no_rush: [partCard("a")] };
  const jess = fakeChats(
    { chats: { c: chat("c") } },
    { ...answers, "GET /api/decisions": () => Response.json(cards) },
  );
  return { state, jess, ...renderAt(address) };
}

const give = (label: string, files: File[]) => {
  fireEvent.change(screen.getByLabelText(label), { target: { files } });
};
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

it("starts a chat with what you attach, sends it, and goes through it once read", async () => {
  const { state, jess, router } = open("/chats");
  await screen.findByRole("button", { name: "Bring files over" });
  give("Files to bring over", [EXPORT]);
  expect(screen.getByRole("textbox", { name: "Where does it come from?" })).toHaveValue("Notion");
  press("Bring it over");
  await waitFor(() => {
    expect(state.writes).toEqual([
      [
        "POST /api/imports",
        {
          chat_id: "started",
          source: "Notion",
          files: [{ name: EXPORT.name, size_bytes: 10 }],
        },
      ],
      ["going", { do: "start" }],
    ]);
  });
  expect(jess.writes[0]?.[1]).toMatchObject({ text: expect.stringContaining("Notion") as string });
  expect(router.state.location.href).toBe("/chats?open=started");
  expect(await screen.findByText(EXPORT.name)).toBeVisible();
});

it("goes on from what Jess has when the same file is added again after a cut", async () => {
  const { state } = open("/chats?open=c", {
    imports: [bringing({ state: "uploading", going: null })],
    files: [{ number: 1, name: EXPORT.name, size_bytes: 10, received: 4 }],
  });
  expect(await screen.findByRole("meter", { name: "Added so far" })).toHaveAttribute(
    "aria-valuenow",
    "40",
  );
  give("The same files again", [new File(["other"], EXPORT.name)]);
  expect(screen.getByText(/That isn't the same/)).toBeVisible();
  // More of it had arrived than this page knows
  const [file] = state.files;
  if (file) file.received = 6;
  give("The same files again", [EXPORT]);
  await waitFor(() => {
    expect(state.offsets).toEqual([4, 6]);
  });
  await waitFor(() => {
    expect(state.writes).toEqual([["going", { do: "start" }]]);
  });
});

it("goes through it all the same when the answer to the last piece is lost", async () => {
  const cut = { state: "uploading", going: null } as const;
  const file = { number: 1, name: EXPORT.name, size_bytes: 10, received: 0 };
  // The first answer never comes; the second try finds an import that is no longer uploading
  const { state } = open("/chats?open=c", { imports: [bringing(cut)], files: [file] }, (now) => {
    if (now.offsets.length === 1) throw new TypeError("cut");
    return Response.json({ error: "not_uploading" }, { status: 409 });
  });
  await screen.findByRole("meter", { name: "Added so far" });
  give("The same files again", [EXPORT]);
  await screen.findByText(/I can't be reached/);
  act(() => {
    window.dispatchEvent(new Event("online"));
  });
  await waitFor(() => {
    expect(state.writes).toEqual([["going", { do: "start" }]]);
  });
  expect(state.offsets).toEqual([0, 0]);
  expect(screen.queryByText(/I couldn't take these files/)).toBeNull();
});

it("shows no file of yours for what Jess read from an app itself", async () => {
  open("/chats?open=c", {
    imports: [bringing({ source: "Tidy", from_app: true, state: "reading", going: null })],
    files: [{ number: 1, name: "tasks.json", size_bytes: 10, received: 10 }],
  });
  expect(await screen.findByText("Going over Tidy")).toBeVisible();
  expect(screen.queryByText("tasks.json")).toBeNull();
});

it("shows where each part is, live, and opens the first, pauses, and deletes the file", async () => {
  const asked = part("a", "Tasks", { state: "asked" });
  const { state, router } = open("/chats?open=c", {
    imports: [bringing()],
    parts: [asked, part("b", "House", { state: "preparing" }), SCRIPTS, part("g", "Garden")],
  });
  const beside = within(await screen.findByRole("complementary", { name: "The parts" }));
  const house = () => beside.getByText("House").closest(".line");
  await waitFor(() => {
    expect(house()).toHaveTextContent("Working on it");
  });
  // Nothing brings scripts over yet, so they are never what comes next
  expect(beside.getByText("Scripts").closest(".line")).toHaveTextContent("Not yet");
  expect(beside.getByText("Garden").closest(".line")).toHaveTextContent("Next");

  state.parts = [asked, part("b", "House", { state: "asked" }), SCRIPTS];
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["imports"] });
  });
  await waitFor(() => {
    expect(house()).toHaveTextContent("Waiting for you");
  });

  press("Pause");
  await screen.findByRole("button", { name: "Go on" });
  press("Delete it now");
  press("Delete it");
  await beside.findByText("The file is deleted. What you kept stays.");
  expect(state.writes).toEqual([
    ["going", { do: "pause" }],
    ["delete", null],
  ]);

  press("Open the first");
  await waitFor(() => {
    expect(router.state.location.href).toBe("/inbox?open=card-a");
  });
});

it.each([
  ["notion-export-2026-12-28.zip", "Notion"],
  ["My_Assistant backup (3).tar.gz", "My Assistant"],
  ["export.zip", ""],
])("guesses where %s comes from", (name, from) => {
  expect(guessedFrom(name)).toBe(from);
});
