// Recording (daily-5-capture.js: Recording, Holding the mic, Read first, Waiting to go), by keyboard and by touch.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { keepPiece, type KeptRecording, keptCaptures, newId } from "@/lib/captures-kept";
import { renderAt } from "@/test/app";
import { fakeCaptures, fakeMicrophone } from "@/test/fake-captures";
import { setOnline } from "@/test/fake-jess";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

type Jess = ReturnType<typeof fakeCaptures>;

/** Press a button of the panel. */
const press = (name: string) => {
  const panel = within(screen.getByRole("dialog", { name: "Add" }));
  fireEvent.click(panel.getByRole("button", { name }));
};
const live = () => {
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["captures"] });
  });
};
/** Jess has written down the one recording it has. */
const writtenDown = (jess: Jess, text: string) => {
  Object.assign(jess.captures[0] ?? {}, { state: "to_read", text });
  live();
};

/** The app open at the panel, and its mic. */
async function openMic() {
  renderAt("/chats");
  fireEvent.click(await screen.findByRole("button", { name: "Add something" }));
  const panel = await screen.findByRole("dialog", { name: "Add" });
  const mic = panel.querySelector(".mic");
  if (!mic) throw new Error("The panel has no mic");
  return mic;
}

it("records from a tap to Send, in pieces, and sends them as one", async () => {
  const jess = fakeCaptures();
  const mic = fakeMicrophone();
  fireEvent.click(await openMic());
  expect(await screen.findByRole("heading", { name: "Listening" })).toBeInTheDocument();
  mic.speak("Book the ");
  mic.speak("train");
  press("Send");
  await waitFor(() => {
    expect(jess.sent).toMatchObject([{ body: "Book the train" }]);
  });
  expect(await screen.findByText("Writing down what you said")).toBeInTheDocument();
  await waitFor(async () => {
    expect(await keptCaptures()).toEqual([]);
  });
});

it("lets you read and correct the text before it goes", async () => {
  const jess = fakeCaptures();
  const mic = fakeMicrophone();
  fireEvent.click(await openMic());
  await screen.findByRole("heading", { name: "Listening" });
  mic.speak("…");
  press("Read first");
  await waitFor(() => {
    expect(jess.captures).toMatchObject([{ read_first: true }]);
  });
  writtenDown(jess, "Ask Martha");
  const note = await screen.findByRole("textbox", { name: "Your note" });
  expect(note).toHaveValue("Ask Martha");
  fireEvent.change(note, { target: { value: "Ask Marta" } });
  press("Send");
  await waitFor(() => {
    expect(jess.writes).toEqual([
      [`PUT /api/captures/${jess.captures[0]?.id ?? ""}/text`, { text: "Ask Marta" }],
    ]);
  });
});

it("says the text of the Jess bar's mic in a chat, and keeps no recording", async () => {
  const said: unknown[] = [];
  const jess = fakeCaptures({
    "POST /api/chats": (_, { body }) => {
      said.push(body);
      return Response.json({
        chat_id: "c1",
        message_id: "m1",
        run_id: null,
        waits: false,
        keys: [],
      });
    },
  });
  const mic = fakeMicrophone();
  const { router } = renderAt("/chats");
  const field = await screen.findByRole("textbox", { name: "Ask Jess" });
  const button = field.parentElement?.querySelector(".mic");
  if (!button) throw new Error("The bar has no mic");
  fireEvent.click(button);
  await screen.findByRole("heading", { name: "Listening" });
  mic.speak("…");
  press("Send");
  await waitFor(() => {
    expect(jess.captures).toHaveLength(1);
  });
  writtenDown(jess, "What is on Friday?");
  await waitFor(() => {
    expect(router.state.location.search).toEqual({ open: "c1" });
  });
  expect(said).toMatchObject([{ text: "What is on Friday?" }]);
  expect(await keptCaptures()).toEqual([]);
  expect(jess.captures).toEqual([]);
});

const touch = (target: Element | Window, type: string, x = 0, y = 0) => {
  const at = { pointerId: 1, pointerType: "touch", isPrimary: true, clientX: x, clientY: y };
  // jsdom has no PointerEvent of its own: its fields are what the app reads
  fireEvent(target, Object.assign(new Event(type, { bubbles: true, cancelable: true }), at));
};

/** The mic held down until the panel says so, and a word said. */
async function holdMic() {
  const mic = fakeMicrophone();
  touch(await openMic(), "pointerdown");
  expect(await screen.findByText("Let go to send.")).toBeInTheDocument();
  mic.speak("Hello");
}

it("sends when a held mic is let go", async () => {
  const jess = fakeCaptures();
  await holdMic();
  touch(window, "pointerup");
  await waitFor(() => {
    expect(jess.sent).toMatchObject([{ body: "Hello" }]);
  });
});

it("cancels when the finger slides left, and keeps nothing", async () => {
  const jess = fakeCaptures();
  await holdMic();
  touch(window, "pointermove", -100, 0);
  expect(await screen.findByRole("combobox", { name: "Add something" })).toBeInTheDocument();
  await waitFor(async () => {
    expect(await keptCaptures()).toEqual([]);
  });
  expect(jess.sent).toEqual([]);
});

it("goes hands-free when the finger slides up, or lifts at once", async () => {
  const jess = fakeCaptures();
  await holdMic();
  touch(window, "pointermove", 0, -100);
  touch(window, "pointerup", 0, -100);
  expect(await screen.findByRole("heading", { name: "Listening" })).toBeInTheDocument();
  expect(jess.sent).toEqual([]);
  press("Discard");

  const mic = (await screen.findByRole("dialog", { name: "Add" })).querySelector(".mic");
  if (!mic) throw new Error("The panel has no mic");
  await waitFor(async () => {
    expect(await keptCaptures()).toEqual([]);
  });
  touch(mic, "pointerdown");
  touch(window, "pointerup");
  // The click a touch ends with starts nothing more
  fireEvent.click(mic);
  expect(await screen.findByRole("button", { name: "Read first" })).toBeInTheDocument();
});

it("says how to allow a microphone that was refused", async () => {
  fakeCaptures();
  fakeMicrophone("NotAllowedError");
  fireEvent.click(await openMic());
  expect(await screen.findByRole("alert")).toHaveTextContent("set Microphone to Allow");
});

it("records again after one discarded while the microphone opened", async () => {
  const jess = fakeCaptures();
  const mic = fakeMicrophone();
  let allow: () => void = () => undefined;
  mic.slow = new Promise((resolve) => {
    allow = resolve;
  });
  fireEvent.click(await openMic());
  await screen.findByRole("heading", { name: "Opening the microphone" });
  press("Discard");
  press("Record");
  allow();
  expect(await screen.findByRole("heading", { name: "Listening" })).toBeInTheDocument();
  mic.speak("Hello");
  press("Send");
  await waitFor(() => {
    expect(jess.sent).toMatchObject([{ body: "Hello" }]);
  });
});

it("offers a recording that stopped by itself", async () => {
  const jess = fakeCaptures();
  const mic = fakeMicrophone();
  fireEvent.click(await openMic());
  await screen.findByRole("heading", { name: "Listening" });
  mic.speak("Half a thought");
  mic.cut();
  expect(await screen.findByRole("heading", { name: "1 recording is waiting" })).toBeVisible();
  press("Send");
  await waitFor(() => {
    expect(jess.sent).toMatchObject([{ body: "Half a thought" }]);
  });
});

it("offers a recording cut by closing the app when it opens again", async () => {
  const jess = fakeCaptures();
  const cut: KeptRecording = {
    ...newId(),
    kind: "recording",
    mediaType: "audio/webm",
    length: 192_000,
    state: "open",
    readFirst: false,
    chat: null,
  };
  await keepPiece(cut, 0, new TextEncoder().encode("Half a").buffer);
  await keepPiece(cut, 1, new TextEncoder().encode(" thought").buffer);

  renderAt("/chats");
  expect(await screen.findByText(/3 min 12$/)).toBeInTheDocument();
  expect(jess.sent).toEqual([]);
  press("Send");
  await waitFor(() => {
    expect(jess.sent).toMatchObject([{ key: cut.id, body: "Half a thought" }]);
  });
});

it("says why a recording waits, and tries it again or deletes it", async () => {
  const jess = fakeCaptures();
  const mic = fakeMicrophone();
  const button = await openMic();
  setOnline(false);
  fireEvent.click(button);
  await screen.findByRole("heading", { name: "Listening" });
  mic.speak("Hello");
  press("Send");
  fireEvent.click(await screen.findByRole("button", { name: "1 recording is waiting" }));
  expect(await screen.findByText(/^Saved on this device\. No network/)).toBeInTheDocument();
  setOnline(true);
  await waitFor(() => {
    expect(jess.sent).toHaveLength(1);
  });

  // Jess has it, and couldn't write it down
  const [failed] = jess.captures;
  Object.assign(failed ?? {}, { state: "failed", failure: "no_credit", why: "No credit is left." });
  live();
  expect(await screen.findByText("No credit is left.")).toBeInTheDocument();
  press("Try now");
  press("Delete");
  await waitFor(() => {
    expect(jess.captures).toEqual([]);
  });
  expect(jess.writes.map(([what]) => what)).toEqual([
    `POST /api/captures/${failed?.id ?? ""}/try`,
    `DELETE /api/captures/${failed?.id ?? ""}`,
  ]);
});
