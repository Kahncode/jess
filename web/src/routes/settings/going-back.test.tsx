// Going back to a time and undoing it, confirmed with a passkey, in the Backups page.

import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { backups } from "@/test/fake-backups";
import { fakeEventSource, FakeEventSource, serve } from "@/test/fakes";

type GoingBack = Schemas["GoingBackView"];

const HOUR = 3600_000;
const ago = (hours: number) => new Date(Date.now() - hours * HOUR);
const ASKED = "01900000-0000-7000-8000-000000000001";
const CREDENTIAL = {
  id: "AQ",
  rawId: new Uint8Array([1]).buffer,
  type: "public-key",
  authenticatorAttachment: "platform",
  getClientExtensionResults: () => ({}),
  response: {
    clientDataJSON: new Uint8Array([2]).buffer,
    authenticatorData: new Uint8Array([3]).buffer,
    signature: new Uint8Array([4]).buffer,
    userHandle: null,
  },
};

/** Jess with a week of backups. `state.goingBack`: what the server says it did. */
function fakeJess(more: Partial<GoingBack> = {}, refuse?: { status: number; error: string }) {
  const state = {
    goingBack: { earliest: ago(7 * 24).toISOString(), last: null, undo: null, ...more },
    asked: [] as unknown[],
    answered: [] as string[],
  };
  serve({
    "GET /api/session": () => Response.json({ id: "d1" }),
    "GET /api/settings": () =>
      Response.json({ shortcuts: {}, keys_shown: true, locale: "en-GB", region_override: "GB" }),
    "GET /api/backups": () => Response.json(backups({ going_back: state.goingBack })),
    "GET /api/recovery-kit": () => Response.json(null),
    "POST /api/backups/going-back": (_, sent) => {
      if (refuse) return Response.json({ error: refuse.error }, { status: refuse.status });
      state.asked.push(sent.body);
      const options = { challenge: "AQID", rpId: "jess.test", allowCredentials: [] };
      return Response.json({ change_set_id: null, value: { id: ASKED, options } });
    },
    "POST /api/backups/going-back/*": (url, sent) => {
      state.answered.push(url.pathname.split("/").at(-1) ?? "");
      expect(sent.body).toMatchObject({ credential: { response: { signature: "BA" } } });
      return Response.json({ change_set_id: null, value: null }, { status: 202 });
    },
  });
  return state;
}

function device(answer: unknown = CREDENTIAL) {
  Object.defineProperty(navigator, "credentials", {
    configurable: true,
    value: { get: vi.fn(() => Promise.resolve(answer)) },
  });
}

/** `Mon 21/12 18:00` of a local time. */
const local = (at: Date) =>
  new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

const confirm = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Confirm with your passkey" }));
};

/** As the live stream says once Jess is back. */
const isBack = () => {
  FakeEventSource.latest().emit("reset");
};

beforeEach(() => {
  fakeEventSource();
  device();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("goes back to the time picked once your passkey confirms it, and says when it is done", async () => {
  const jess = fakeJess();
  const { router } = renderAt("/settings/backups");
  const at = new Date(Math.floor(ago(50).getTime() / 60_000) * 60_000);
  fireEvent.change(await screen.findByLabelText("When"), { target: { value: local(at) } });
  fireEvent.click(screen.getByRole("button", { name: "Go back to this time" }));

  expect(await screen.findByText("Your connections and keys stay as they are now")).toBeVisible();
  expect(jess.asked).toEqual([]);
  await confirm();

  expect(await screen.findByText(/I stop now/)).toBeVisible();
  expect(jess.asked).toEqual([{ action: "go_back", at: at.toISOString() }]);
  expect(jess.answered).toEqual([ASKED]);
  const done = { action: "go_back", outcome: "done", at: at.toISOString(), reason: null } as const;
  jess.goingBack = {
    ...jess.goingBack,
    last: { id: ASKED, ...done },
    undo: { id: ASKED, at: at.toISOString(), until: ago(-7 * 24).toISOString() },
  };
  isBack();

  expect(await screen.findByRole("button", { name: "Undo going back" })).toBeInTheDocument();
  expect(router.state.location.href).toBe("/settings/backups");
});

it("says why when it didn't work, and lets you try again", async () => {
  const jess = fakeJess();
  renderAt(`/settings/backups?open=go-back&at=${ago(3).toISOString()}`);
  await confirm();
  await screen.findByText(/I stop now/);

  const failed = { action: "go_back", outcome: "failed", at: null } as const;
  jess.goingBack = {
    ...jess.goingBack,
    last: { id: ASKED, ...failed, reason: "there is too little free disk space" },
  };
  isBack();

  expect(await screen.findByText(/nothing changed: there is too little/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Confirm with your passkey" })).toBeInTheDocument();
});

it("undoes it, with your passkey too", async () => {
  const undo = { id: "u1", at: ago(30).toISOString(), until: ago(-24).toISOString() };
  const jess = fakeJess({ undo });
  const { router } = renderAt("/settings/backups");
  fireEvent.click(await screen.findByRole("button", { name: "Undo going back" }));
  await confirm();
  await waitFor(() => {
    expect(jess.asked).toEqual([{ action: "undo", undoes: "u1" }]);
  });
  await screen.findByText(/I stop now/);

  const done = { action: "undo", outcome: "done", at: null, reason: null } as const;
  jess.goingBack = { ...jess.goingBack, last: { id: ASKED, ...done }, undo: null };
  isBack();

  expect(await screen.findByText("Undid going back")).toBeInTheDocument();
  expect(router.state.location.href).toBe("/settings/backups");
});

it.each([
  ["before the oldest backup", 8 * 24, "I have no backup from before then."],
  ["later than now", -2, "That time isn't here yet."],
])("asks for nothing at a time %s", async (_, hours, said) => {
  fakeJess();
  renderAt("/settings/backups");
  const when = await screen.findByLabelText("When");
  fireEvent.change(when, { target: { value: local(ago(hours)) } });
  fireEvent.click(screen.getByRole("button", { name: "Go back to this time" }));

  expect(await screen.findByText(said)).toBeVisible();
  expect(when).toBeInTheDocument();
});

it("changes nothing without a passkey, and says how to get one that can confirm", async () => {
  device(null);
  const jess = fakeJess();
  const { unmount } = renderAt(`/settings/backups?open=go-back&at=${ago(3).toISOString()}`);
  await confirm();
  expect(await screen.findByText(/No passkey answered/)).toBeVisible();
  expect(jess.answered).toEqual([]);
  unmount();

  fakeJess({}, { status: 409, error: "no_confirming_passkey" });
  renderAt(`/settings/backups?open=go-back&at=${ago(3).toISOString()}`);
  await confirm();
  expect(await screen.findByText(/sudo jess setup-code/)).toBeVisible();
});
