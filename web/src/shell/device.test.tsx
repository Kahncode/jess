// What the app reports for its name in Settings, Devices: when it opens, and each time it is shown.

import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { device, fakeSettings, type Held, passkey } from "@/test/fake-settings";
import { browserSays, modelGiven, openedInstalled } from "@/test/fake-browser";
import { fakeEventSource } from "@/test/fakes";

const ANDROID =
  "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/131.0.0.0 Mobile Safari/537.36";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** Jess keeping what this device reports, its user agent `userAgent`. */
function jessKnowing(userAgent: string): Held {
  let here: Schemas["DeviceView"] = { ...device("d1", "k1", true), user_agent: userAgent };
  const held: Held = fakeSettings({ devices: [here], passkeys: [passkey("k1", true)] }, undefined, {
    "GET /api/session": () => Response.json(here),
    "GET /api/devices": () => Response.json([here]),
    "PUT /api/session": (_, sent) => {
      here = { ...here, ...(sent.body as object) };
      held.writes.push(["PUT /api/session", sent.body]);
      return Response.json({ change_set_id: null, summary: null, value: null });
    },
  });
  return held;
}

it("names the app once opened installed, and the browser again once opened there", async () => {
  browserSays({ userAgentData: modelGiven(() => Promise.resolve({ model: "Pixel 8" })) });
  openedInstalled(true);
  const jess = jessKnowing(ANDROID);
  renderAt("/settings/devices");
  expect(await screen.findByText("Jess app on Pixel 8")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign out Jess app on Pixel 8" })).toBeInTheDocument();

  openedInstalled(false);
  fireEvent(document, new Event("visibilitychange"));
  expect(await screen.findByText("Chrome on Pixel 8")).toBeInTheDocument();
  expect(jess.writes).toHaveLength(2);
});
