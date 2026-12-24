// How Settings, Devices names a device and a passkey: a device from its browser's own name for itself (its user agent)
// and what the app reported of it (shell/this-device.ts), a passkey from whether it is synced.

import type { Schemas } from "@/api/client";

const SYSTEMS: [RegExp, string][] = [
  [/iPhone/, "iPhone"],
  [/iPad/, "iPad"],
  [/Android/, "Android"],
  [/Windows/, "Windows"],
  [/CrOS/, "ChromeOS"],
  [/Macintosh|Mac OS X/, "macOS"],
  [/Linux/, "Linux"],
];

// In this order: Edge, Opera and Samsung Internet also say Chrome, and Chrome also says Safari
const BROWSERS: [RegExp, string][] = [
  [/Edg(e|A|iOS)?\//, "Edge"],
  [/OPR\//, "Opera"],
  [/SamsungBrowser\//, "Samsung Internet"],
  [/Firefox\/|FxiOS\//, "Firefox"],
  [/Chrome\/|CriOS\//, "Chrome"],
  [/Safari\//, "Safari"],
];

const found = (names: [RegExp, string][], userAgent: string) =>
  names.find(([pattern]) => pattern.test(userAgent))?.[1];

type Named = Pick<Schemas["DeviceView"], "user_agent" | "model" | "brave" | "installed">;

/** "Chrome on Pixel 8", "Safari on iPhone", or "Jess app on Pixel 8" by `assistant`'s name when last opened so. */
export function deviceName(device: Named, assistant: string): string {
  const userAgent = device.user_agent ?? "";
  const on = device.model ?? found(SYSTEMS, userAgent);
  const browser = device.brave ? "Brave" : found(BROWSERS, userAgent);
  const what = device.installed ? `${assistant} app` : browser;
  if (on) return `${what ?? "A browser"} on ${on}`;
  return what ?? "A browser that didn't say its name";
}

/** A synced passkey lives in a password manager; one that isn't, on a security key or in the device itself. */
export function passkeyName(multiDevice: boolean): string {
  return multiDevice ? "Password manager" : "Security key";
}

/** A day as it reads inside a sentence: "today 08:12", "Tue 22/12". */
export function inSentence(text: string): string {
  return /^(Today|Yesterday|Tomorrow|Just now)\b/.test(text)
    ? text.charAt(0).toLowerCase() + text.slice(1)
    : text;
}
