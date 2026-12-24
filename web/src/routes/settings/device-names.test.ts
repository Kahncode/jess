import { expect, it } from "vitest";

import { deviceName } from "@/routes/settings/device-names";

const UNTOLD = { model: null, brave: false, installed: false };

const KIT = "AppleWebKit/537.36 (KHTML, like Gecko)";
const WEBKIT = "AppleWebKit/605.1.15 (KHTML, like Gecko)";
const WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)";
const LINUX = "Mozilla/5.0 (X11; Linux x86_64)";
const ANDROID = "Mozilla/5.0 (Linux; Android 10; K)";
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X)";
const IPAD = "Mozilla/5.0 (iPad; CPU OS 18_1 like Mac OS X)";
const CHROME_ON_ANDROID = `${ANDROID} ${KIT} Chrome/131.0.0.0 Mobile Safari/537.36`;

it.each([
  [`${WINDOWS} ${KIT} Chrome/131.0.0.0 Safari/537.36`, "Chrome on Windows"],
  [`${MAC} ${KIT} Chrome/131.0.0.0 Safari/537.36`, "Chrome on macOS"],
  [`${LINUX} ${KIT} Chrome/131.0.0.0 Safari/537.36`, "Chrome on Linux"],
  [CHROME_ON_ANDROID, "Chrome on Android"],
  [`${IPHONE} ${WEBKIT} CriOS/131.0 Mobile/15E148 Safari/604.1`, "Chrome on iPhone"],
  [`${IPAD} ${WEBKIT} CriOS/131.0 Mobile/15E148 Safari/604.1`, "Chrome on iPad"],
  [`${WINDOWS} ${KIT} Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0`, "Edge on Windows"],
  [`${MAC} ${KIT} Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0`, "Edge on macOS"],
  [`${LINUX} ${KIT} Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0`, "Edge on Linux"],
  [`${CHROME_ON_ANDROID} EdgA/131.0.0.0`, "Edge on Android"],
  [`${IPHONE} ${WEBKIT} Version/18.0 EdgiOS/131.0 Mobile/15E148 Safari/604.1`, "Edge on iPhone"],
  [`${IPAD} ${WEBKIT} Version/18.0 EdgiOS/131.0 Mobile/15E148 Safari/604.1`, "Edge on iPad"],
  [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Firefox on Windows",
  ],
  [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Firefox on macOS",
  ],
  ["Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0", "Firefox on Linux"],
  ["Mozilla/5.0 (Android 14; Mobile; rv:133.0) Gecko/133.0 Firefox/133.0", "Firefox on Android"],
  [`${IPHONE} ${WEBKIT} FxiOS/133.0 Mobile/15E148 Safari/605.1.15`, "Firefox on iPhone"],
  [`${IPAD} ${WEBKIT} FxiOS/133.0 Mobile/15E148 Safari/605.1.15`, "Firefox on iPad"],
  [`${MAC} ${WEBKIT} Version/18.1 Safari/605.1.15`, "Safari on macOS"],
  [`${IPHONE} ${WEBKIT} Version/18.1 Mobile/15E148 Safari/604.1`, "Safari on iPhone"],
  [`${IPAD} ${WEBKIT} Version/18.1 Mobile/15E148 Safari/604.1`, "Safari on iPad"],
  [`${WINDOWS} Something/1.0`, "A browser on Windows"],
  ["curl/8.5.0", "A browser that didn't say its name"],
  [null, "A browser that didn't say its name"],
])("names %s", (user_agent, name) => {
  expect(deviceName({ ...UNTOLD, user_agent }, "Jess")).toBe(name);
});

it.each([
  [
    { user_agent: `${MAC} ${WEBKIT} Version/18.1 Safari/605.1.15`, model: "iPad" },
    "Safari on iPad",
  ],
  [{ model: "Pixel 8" }, "Chrome on Pixel 8"],
  [{ brave: true }, "Brave on Android"],
  [{ model: "Pixel 8", installed: true }, "Ada app on Pixel 8"],
  [{ installed: true, brave: true }, "Ada app on Android"],
])("names a device that reported %o", (reported, name) => {
  expect(deviceName({ ...UNTOLD, user_agent: CHROME_ON_ANDROID, ...reported }, "Ada")).toBe(name);
});
