import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { openWhatIsPressed } from "@/shell/told-opened";
import { renderAt } from "@/test/app";
import { browserSays } from "@/test/fake-browser";
import { card, fakeJess } from "@/test/fake-jess";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

const question = (id: string, title: string) =>
  card(id, {
    template: "choose",
    title,
    line: null,
    options: [
      { key: "a", label: `Thursday for ${id}`, suggested: false },
      { key: "b", label: `Tuesday for ${id}`, suggested: false },
    ],
  });
const DENTIST = question("c1", "Dentist?");
const HALL = question("c2", "The hall is taken");
const told = (id: string, title: string, more: object = {}) => ({
  id: `m-${id}`,
  title,
  body: "They hold both until 18:00.",
  opens: `/inbox?open=${id}`,
  less: [`n-${id}`],
  ...more,
});

beforeEach(fakeEventSource);
afterEach(() => {
  vi.unstubAllGlobals();
});

async function open(path: string, more: Parameters<typeof fakeJess>[1] = {}) {
  const jess = fakeJess([HALL, DENTIST], more);
  const app = renderAt(path);
  await waitFor(() => FakeEventSource.latest());
  // Its cards were read
  await screen.findAllByRole("link", { name: /Inbox.*2/ });
  const notify = (notice: object) => {
    act(() => {
      FakeEventSource.latest().emit("notice", notice);
    });
  };
  return { ...jess, ...app, notify };
}
const notice = (name: string) => screen.findByRole("region", { name: `Notification: ${name}` });

it("shows a notification with the app in front, as text, and opens its card", async () => {
  const { notify, router } = await open("/week");
  notify(told("c1", "Dentist?", { body: "<img src=x onerror=alert(1)>" }));
  const shown = await notice("Dentist?");
  expect(shown.querySelector("img")).toBeNull();
  fireEvent.click(within(shown).getByRole("button", { name: "Open" }));
  await screen.findByRole("button", { name: /Thursday for c1/ });
  expect(router.state.location.href).toBe("/inbox?open=c1");
  expect(screen.queryByRole("region", { name: /^Notification/ })).toBeNull();
});

it("shows several as one, which drops those answered meanwhile", async () => {
  const { notify, state, queryClient } = await open("/week");
  notify(told("c1", "Dentist?"));
  notify(told("c2", "The hall is taken"));
  expect(await notice("2 things for you")).toHaveTextContent(/Dentist\?\s*The hall is taken/);
  state.open = [HALL];
  await act(() => queryClient.invalidateQueries({ queryKey: ["inbox"] }));
  await notice("The hall is taken");
});

it("says Less of this from the notice, and what it then waits for", async () => {
  const said: unknown[] = [];
  const { notify } = await open("/week", {
    "POST /api/notifications/less": (_, { body }) => {
      said.push(body);
      return Response.json({ change_set_id: "cs1", summary: "", value: "From now on this waits." });
    },
  });
  notify(told("c1", "Dentist?"));
  fireEvent.click(within(await notice("Dentist?")).getByRole("button", { name: "Less of this" }));
  await screen.findByText("From now on this waits");
  expect(said).toEqual([{ notifications: ["n-c1"] }]);
  expect(screen.queryByRole("region", { name: /^Notification/ })).toBeNull();
  // A reminder doesn't offer it
  notify(told("c2", "Call the bank", { less: [] }));
  const reminder = await notice("Call the bank");
  expect(within(reminder).queryByRole("button", { name: "Less of this" })).toBeNull();
});

/** The service worker of this window, which says what was pressed. */
function pressing(app: Awaited<ReturnType<typeof open>>) {
  const worker = new EventTarget();
  browserSays({ serviceWorker: worker });
  openWhatIsPressed(app.router, app.queryClient);
  return (opens: string) => {
    act(() => {
      worker.dispatchEvent(new MessageEvent("message", { data: { type: "open-told", opens } }));
    });
  };
}

it("opens the card of a notification pressed while the Inbox shows another, each time", async () => {
  const app = await open("/inbox?open=c2");
  const press = pressing(app);
  await screen.findByRole("button", { name: /Thursday for c2/ });
  press("/inbox?open=c1");
  await screen.findByRole("button", { name: /Thursday for c1/ });
  fireEvent.keyDown(document.body, { key: "k" });
  await screen.findByRole("button", { name: /Thursday for c2/ });
  press("/inbox?open=c1");
  await screen.findByRole("button", { name: /Thursday for c1/ });
});

it("asks to sign in first when signed out, then opens the card", async () => {
  const app = await open("/week");
  const press = pressing(app);
  app.state.signedOut = true;
  act(() => {
    FakeEventSource.latest().refuse();
  });
  await waitFor(() => {
    expect(app.router.state.location.pathname).toBe("/sign-in");
  });
  press("/inbox?open=c1");
  await waitFor(() => {
    expect(app.router.state.location.search).toEqual({ next: "/inbox?open=c1" });
  });
});

it("opens the Inbox and says so when the card was answered already", async () => {
  await open("/inbox?open=gone", {
    "GET /api/decisions/*": () =>
      Response.json({ ...question("gone", "Book the hall?"), state: "answered" }),
  });
  expect(await screen.findByText("“Book the hall?” was answered already.")).toBeVisible();
  expect(screen.getByRole("button", { name: /Thursday for c2/ })).toBeVisible();
});

it("offers Less of this on a card that interrupted you", async () => {
  const sent = { id: "n1", state: "sent", can_less: true };
  await open("/inbox?open=c1", {
    "GET /api/notifications": (url) =>
      Response.json(url.searchParams.get("decision_id") === "c1" ? [sent] : []),
    "GET /api/decisions/*": () => Response.json(DENTIST),
  });
  await screen.findByRole("button", { name: "Less of this" });
  expect(screen.queryByText(/already/)).toBeNull();
});
