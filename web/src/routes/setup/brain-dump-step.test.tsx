// Onboarding, Brain dump and What I understood (setup-onboarding-2.js).

import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeImports } from "@/test/fake-imports";
import { fakeMicrophone } from "@/test/fake-captures";
import { chat } from "@/test/fake-chats";
import { fakeModels, modelAnswers, PICKED } from "@/test/fake-models";
import { asking, fakeReview, thing } from "@/test/fake-review";
import { fakeEventSource } from "@/test/fakes";

const STEP = "/setup/brain-dump";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

function fakeStep(picked = true) {
  const progress = { finished_at: null, marks: {} };
  const things = [
    thing("train", "Book the train", "added", { estimate_min: 10 }),
    asking(thing("boiler", "Something about the boiler", "asked"), "What about the boiler?", [
      "Get quotes",
      "Call Mr. Brandt",
    ]),
  ];
  const { jess } = fakeReview(
    things,
    {},
    {
      ...modelAnswers(fakeModels(picked ? { choices: PICKED } : {})),
      "GET /api/secrets": () => Response.json([]),
      "GET /api/onboarding": () => Response.json(progress),
      "POST /api/onboarding/confirm": (_, { body }) => {
        jess.writes.push(["POST /api/onboarding/confirm", body]);
        return Response.json({ change_set_id: null, summary: null, value: progress });
      },
      ...fakeImports().answers,
      "GET /api/chats": () => Response.json({ chats: [], next_offset: null }),
      "GET /api/chats/*": () => Response.json(chat("brought")),
      "POST /api/chats": () =>
        Response.json({
          chat_id: "brought",
          message_id: "sent",
          run_id: "run",
          waits: false,
          keys: [],
        }),
      "GET /api/plan/first": () => Response.json({ kept: false }),
      "POST /api/plan/first": () => Response.json({ error: "no_jess_calendar" }, { status: 409 }),
    },
  );
  return jess;
}

it("sorts what you type, shows what it understood, then goes on to the first plan", async () => {
  const jess = fakeStep();
  const { router } = renderAt(STEP);
  // The app's first render, the slow part, is over before the wait for the step's own data starts
  await act(() => router.load());
  await screen.findByRole("heading", { name: "Tell me what's on your mind" });
  press("Sort it");
  expect(await screen.findByText(/Say or type something first/)).toBeVisible();

  const text = "Book the train, something about the boiler";
  fireEvent.change(screen.getByRole("textbox", { name: "Type it" }), { target: { value: text } });
  press("Sort it");
  expect(await screen.findByRole("heading", { name: "What about the boiler?" })).toBeVisible();
  expect(screen.getByRole("list", { name: "Added" })).toHaveTextContent("Book the train");
  expect(jess.sent.map(({ body }) => body)).toMatchObject([{ text, source: "typed" }]);

  press("Continue");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/first-plan");
  });
  expect(jess.writes).toEqual([["POST /api/onboarding/confirm", { key: "brain-dump" }]]);
});

it("takes what you say, in the step itself", async () => {
  const jess = fakeStep();
  const mic = fakeMicrophone();
  renderAt(STEP);
  fireEvent.click(await screen.findByRole("button", { name: "Record" }));
  await screen.findByRole("button", { name: "Send" });
  mic.speak("Book the train");
  press("Send");
  expect(await screen.findByRole("heading", { name: "2 things from your note" })).toBeVisible();
  expect(jess.captures.at(-1)).toMatchObject({ source: "voice" });
});

it("keeps what you typed when you send a recording, and sorts both", async () => {
  const jess = fakeStep();
  const mic = fakeMicrophone();
  renderAt(STEP);
  const field = await screen.findByRole("textbox", { name: "Type it" });
  fireEvent.change(field, { target: { value: "Call the bank" } });
  press("Record");
  await screen.findByRole("button", { name: "Send" });
  mic.speak("Book the train");
  press("Send");
  expect(await screen.findByText(/I have your recording/)).toBeVisible();
  expect(screen.getByRole("textbox", { name: "Type it" })).toHaveValue("Call the bank");

  press("Sort it");
  await waitFor(() => {
    expect(screen.getAllByRole("heading", { name: "2 things from your note" })).toHaveLength(2);
  });
  expect(jess.captures.at(-1)).toMatchObject({ source: "typed", text: "Call the bank" });
});

it("says it needs a model, and comes back once there is one", async () => {
  fakeStep(false);
  const { router } = renderAt(STEP);
  expect(await screen.findByText(/I need a model to sort what you tell me/)).toBeVisible();
  expect(screen.queryByRole("textbox", { name: "Type it" })).toBeNull();
  press("Set up models");
  expect(
    await screen.findByRole("heading", { name: "Give me a model to think with" }),
  ).toBeVisible();
  press("Back");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe(STEP);
  });
});

it("brings over what you have elsewhere in a chat, which has the way back to the setup", async () => {
  const jess = fakeStep();
  const { router } = renderAt(STEP);
  fireEvent.change(await screen.findByRole("textbox", { name: "Type it" }), {
    target: { value: "Book the train" },
  });
  press("Bring it over");
  await waitFor(() => {
    expect(router.state.location.href).toBe("/chats?open=brought");
  });
  await waitFor(() => {
    expect(jess.sent.map(({ body }) => body)).toMatchObject([{ text: "Book the train" }]);
  });
  expect(jess.writes).toEqual([["POST /api/onboarding/confirm", { key: "brain-dump" }]]);
  fireEvent.click(await screen.findByRole("link", { name: "Go on with the setup" }));
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup");
  });
});
