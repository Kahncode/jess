import { fireEvent, screen, within, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { device, fakeSettings, passkey } from "@/test/fake-settings";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("offers no Remove for the last passkey", async () => {
  fakeSettings({ devices: [device("d1", "k1", true)], passkeys: [passkey("k1", true)] });
  renderAt("/settings/devices");

  expect(await screen.findByText("Your only one, so it stays")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Remove/ })).toBeNull();
});

it("signs out another device at once, staying signed in here", async () => {
  const jess = fakeSettings({
    devices: [device("d1", "k1", true), device("d2", "k1")],
    passkeys: [passkey("k1", true)],
  });
  const { router } = renderAt("/settings/devices");

  expect(await screen.findByText("This device, now")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Sign out Safari on iPhone" }));

  await waitFor(() => {
    expect(jess.writes).toEqual([["DELETE /api/devices/d2", undefined]]);
  });
  expect(router.state.location.pathname).toBe("/settings/devices");
});

it("says which devices removing a passkey signs out, then signs in again when this one is", async () => {
  const jess = fakeSettings({
    devices: [device("d1", "k1", true), device("d2", "k1"), device("d3", "k2")],
    passkeys: [passkey("k1", true), passkey("k2", false)],
  });
  const { router } = renderAt("/settings/devices");

  fireEvent.click(await screen.findByRole("button", { name: "Remove Password manager" }));
  const dialog = screen.getByRole("dialog", { name: "Remove this passkey?" });
  expect(dialog).toHaveTextContent(
    "It also signs out the 2 devices that used it, this one included.",
  );
  expect(jess.writes).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove" }));

  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/sign-in");
  });
  expect(jess.writes).toEqual([["DELETE /api/passkeys/k1", undefined]]);
});
