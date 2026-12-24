import { afterEach, expect, it, vi } from "vitest";

import { thisDevice } from "@/shell/this-device";
import { browserSays, modelGiven, openedInstalled } from "@/test/fake-browser";

const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.1 Safari/605.1.15";
const UNTOLD = { model: null, brave: false, installed: false };

afterEach(() => {
  vi.unstubAllGlobals();
});

it.each([
  ["a browser without hints", {}, {}],
  [
    "a browser that refuses its model",
    { userAgentData: modelGiven(() => Promise.reject(new Error("NotAllowedError"))) },
    {},
  ],
  [
    "a computer, whose model is empty",
    { userAgentData: modelGiven(() => Promise.resolve({ model: "" })) },
    {},
  ],
  [
    "Brave by its brands",
    { userAgentData: { brands: [{ brand: "Chromium" }, { brand: "Brave" }] } },
    { brave: true },
  ],
  ["Brave by its own mark", { brave: {} }, { brave: true }],
  ["an app opened from an iPhone's Home Screen", { standalone: true }, { installed: true }],
  ["an iPad that says it is a Mac", { userAgent: MAC, maxTouchPoints: 5 }, { model: "iPad" }],
  ["a Mac", { userAgent: MAC, maxTouchPoints: 0 }, {}],
])("tells of %s", async (_, hints, told) => {
  openedInstalled(false);
  browserSays(hints);
  expect(await thisDevice()).toEqual({ ...UNTOLD, ...told });
});
