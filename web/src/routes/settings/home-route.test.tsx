import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { HOME_ROUTE, homeRouteQuery } from "@/routes/settings/home-route-data";
import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import {
  DESK,
  type FakeHomeRoute,
  fakeHomeRoute,
  homeRouteAnswers,
  LAPTOP,
} from "@/test/fake-home-route";
import { fakeSettings } from "@/test/fake-settings";

const KEY = "tskey-auth-typed-7c2e";
const ON = {
  turned_on: true,
  running: true,
  joined: true,
  computers: [DESK, LAPTOP],
  computer: DESK,
};

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function show(home: FakeHomeRoute, address = HOME_ROUTE) {
  fakeSettings({}, undefined, homeRouteAnswers(home));
  const shown = renderAt(address);
  /** What Tailscale's container says next, as the page reads it. */
  const says = async (view: Partial<FakeHomeRoute["view"]>) => {
    home.view = { ...home.view, ...view };
    await act(() => shown.queryClient.invalidateQueries({ queryKey: homeRouteQuery.queryKey }));
  };
  return { ...shown, says };
}

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

it("takes the key, then the computer, and says which step a rule too wide sends back to", async () => {
  const home = fakeHomeRoute();
  const { queryClient, says } = show(home);

  fireEvent.change(await screen.findByLabelText("Tailscale key"), { target: { value: KEY } });
  expect(screen.queryByRole("button", { name: "Test it" })).not.toBeInTheDocument();
  press("Join my tailnet");
  expect(await screen.findByText(/^Joining your tailnet/)).toBeInTheDocument();
  expect(screen.queryByLabelText("Tailscale key")).not.toBeInTheDocument();
  expect(home.writes).toEqual([["POST /api/secure-fields/home", KEY]]);
  const cached = queryClient.getQueryCache().getAll();
  expect(JSON.stringify(cached.map((query) => query.state.data))).not.toContain(KEY);

  await says({ running: true, joining: false, joined: true });
  expect(await screen.findByText(/No computer offers itself yet. Go through step 1/)).toBeVisible();
  await says({ computers: [DESK, LAPTOP] });
  const computers = await screen.findByRole("group", { name: "The computer" });
  fireEvent.click(within(computers).getByRole("button", { name: "laptop" }));

  home.tests = [{ problem: "tailnet_reached" }];
  press("Test it");
  expect(await screen.findByText(/I can still reach your devices/)).toBeInTheDocument();
  expect(screen.getByText(/A rule is still too wide.*In step 2/)).toBeInTheDocument();

  press("Test it");
  expect(await screen.findByText(/Sites see 198.51.100.20, your home's/)).toHaveTextContent(
    "The server's is 203.0.113.5",
  );
  expect(home.writes.at(-1)).toEqual(["POST /api/home-route/test", { address: LAPTOP.address }]);
  expect(screen.queryByText("Something is missing")).not.toBeInTheDocument();
});

it("asks for another key when Tailscale refused the first", async () => {
  show(fakeHomeRoute({ running: true, problem: "key_refused" }));
  expect(await screen.findByText(/Tailscale refused this key/)).toBeInTheDocument();
  expect(screen.getByLabelText("Tailscale key")).toBeInTheDocument();
});

it("says when nothing could start, and asks for a key again", async () => {
  show(fakeHomeRoute({ problem: "not_started" }));
  expect(await screen.findByText(/couldn't start what joins your tailnet/)).toBeInTheDocument();
  expect(screen.getByLabelText("Tailscale key")).toBeInTheDocument();
});

it.each([{ joining: true }, { running: true, joined: true, computers: [DESK] }])(
  "leaves the tailnet before any test passed: %o",
  async (view) => {
    const home = fakeHomeRoute(view);
    show(home);
    fireEvent.click(await screen.findByRole("button", { name: "Leave my tailnet" }));
    expect(await screen.findByLabelText("Tailscale key")).toBeInTheDocument();
    expect(home.writes).toEqual([["DELETE /api/home-route", null]]);
  },
);

it("says without alarm that its computer is off, and goes out from the server only once asked", async () => {
  const home = fakeHomeRoute(ON);
  show(home);
  expect(await screen.findByText(/It is off. Until it is back/)).toBeInTheDocument();
  expect(document.querySelector(".settings-body .dot")).toBeNull();

  press("Go out from the server only");
  expect(await screen.findByLabelText("Tailscale key")).toBeInTheDocument();
  expect(home.writes).toEqual([["DELETE /api/home-route", null]]);
});

it.each([
  [{}, "The server"],
  [{ ...ON, on: true }, "desk-computer when it is on, or else the server. It is on. Not used yet"],
])("is reached from Tools and models, which says where I go out from", async (view, words) => {
  const { router } = show(fakeHomeRoute(view), "/settings/tools-and-models");
  const link = await screen.findByRole("link", { name: "Change: Where I go out from" });
  expect(link.closest(".line")).toHaveTextContent(words);
  fireEvent.click(link);

  await screen.findByRole("heading", { name: "Browse from home" });
  const list = within(screen.getByRole("navigation", { name: "Settings" }));
  expect(list.queryByText("Browse from home")).not.toBeInTheDocument();
  expect(list.getByText("Tools and models")).toHaveAttribute("aria-current", "page");
  press("Tools and models");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/settings/tools-and-models");
  });
});
