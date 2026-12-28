import { fireEvent, screen, within, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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

describe("adding a passkey", () => {
  const question = { challenge: "AQID", rpId: "jess.test" };
  const creation = { ...question, user: { id: "amVzcw", name: "jess", displayName: "Jess" } };
  const bytes = new Uint8Array([1]).buffer;
  const answer = (response: object) => ({
    id: "AQ",
    rawId: bytes,
    type: "public-key",
    authenticatorAttachment: "platform",
    getClientExtensionResults: () => ({}),
    response: { clientDataJSON: bytes, ...response },
  });

  /** Jess with one passkey, and a device whose passkey answers `get`. */
  function open(get: unknown) {
    const sent: string[] = [];
    const says = (value: unknown) => (url: URL) => {
      sent.push(url.pathname);
      return Response.json({ change_set_id: null, value });
    };
    fakeSettings(
      { devices: [device("d1", "k1", true)], passkeys: [passkey("k1", true)] },
      undefined,
      {
        "POST /api/passkeys/confirm/options": says({ challenge_id: "c1", options: question }),
        "POST /api/passkeys/options": says({ challenge_id: "c2", options: creation }),
        "POST /api/passkeys": says("k2"),
      },
    );
    const create = vi.fn(() => Promise.resolve(answer({ attestationObject: bytes })));
    Object.defineProperty(navigator, "credentials", {
      configurable: true,
      value: { get: () => Promise.resolve(get), create },
    });
    renderAt("/settings/devices");
    return { sent, create };
  }

  it("asks for one you have, then creates the new one", async () => {
    const { sent, create } = open(
      answer({ authenticatorData: bytes, signature: bytes, userHandle: null }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Add a passkey" }));
    const button = await screen.findByRole("button", { name: "Create a passkey" });
    expect(create).not.toHaveBeenCalled();
    fireEvent.click(button);

    expect(await screen.findByText("Added a passkey.")).toBeInTheDocument();
    expect(sent).toEqual([
      "/api/passkeys/confirm/options",
      "/api/passkeys/options",
      "/api/passkeys",
    ]);
  });

  it("creates nothing when none answers", async () => {
    const { sent, create } = open(null);
    fireEvent.click(await screen.findByRole("button", { name: "Add a passkey" }));

    expect(await screen.findByText(/No passkey answered/)).toBeInTheDocument();
    expect(create).not.toHaveBeenCalled();
    expect(sent).toEqual(["/api/passkeys/confirm/options"]);
  });
});
