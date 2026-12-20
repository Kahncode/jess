// How Settings, Devices names a device and a passkey: from the browser's own name for itself (its user agent), and from
// whether a passkey is synced. Never more than the kind of device, the browser and the system.

export type Kind = "computer" | "phone" | "tablet";

export interface Browser {
  kind: Kind;
  /** "Chrome on Windows", or null when it didn't name itself. */
  name: string | null;
}

const SYSTEMS: [RegExp, string, Kind][] = [
  [/iPhone|iPod/, "iOS", "phone"],
  [/iPad/, "iPadOS", "tablet"],
  [/Android.*Mobile/, "Android", "phone"],
  [/Android/, "Android", "tablet"],
  [/Windows/, "Windows", "computer"],
  [/CrOS/, "ChromeOS", "computer"],
  [/Macintosh|Mac OS X/, "macOS", "computer"],
  [/Linux/, "Linux", "computer"],
];

// In this order: Edge and Opera also say Chrome, and Chrome also says Safari
const BROWSERS: [RegExp, string][] = [
  [/Edg(e|A|iOS)?\//, "Edge"],
  [/OPR\//, "Opera"],
  [/Firefox\/|FxiOS\//, "Firefox"],
  [/Chrome\/|CriOS\//, "Chrome"],
  [/Safari\//, "Safari"],
];

export function browserOf(userAgent: string | null): Browser {
  if (!userAgent) return { kind: "computer", name: null };
  const system = SYSTEMS.find(([pattern]) => pattern.test(userAgent));
  const browser = BROWSERS.find(([pattern]) => pattern.test(userAgent))?.[1];
  const kind = system?.[2] ?? "computer";
  if (!browser) return { kind, name: system ? system[1] : null };
  return { kind, name: system ? `${browser} on ${system[1]}` : browser };
}

/** "This computer", "A phone". */
export function deviceName(kind: Kind, current: boolean): string {
  return `${current ? "This" : "A"} ${kind}`;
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
