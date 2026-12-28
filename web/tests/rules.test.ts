// @vitest-environment node
// Rules a reviewer can't keep by reading: the approval frame is the approval card's alone (D44), and the components'
// CSS and code use only tokens for colors, fonts and durations, so a theme can change them (DESIGN.md, Themes).
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

const src = join(import.meta.dirname, "../src");

function files(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return files(path);
    return /\.(tsx?|css)$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

const name = (path: string) => relative(src, path).replaceAll("\\", "/");
const read = (path: string) => readFileSync(path, "utf8");
// Without comments and module paths: `import … from "@/components/approval"` names a file, not a class
const code = (text: string) =>
  text.replace(
    /\/\*[\s\S]*?\*\/|^\s*\/\/.*$|\s\/\/ .*$|\bfrom\s+"[^"]*"|\bimport\("[^"]*"\)/gm,
    "",
  );

describe("the approval frame", () => {
  // The class as a word in any string, a selector or a class list: "approval", "card approval", `approval ${x}`
  const uses = /(?<![\w-])approval(?![\w-])/;
  const strings = /"[^"\n]*"|'[^'\n]*'|`[^`]*`/g;

  it("is used by the approval card alone", () => {
    const users = files(src)
      // Nor the API's generated types: their "approval" is a value of the API, never a class
      .filter((path) => !path.endsWith(".css") && name(path) !== "api/schema.ts")
      .filter((path) => (code(read(path)).match(strings) ?? []).some((text) => uses.test(text)));
    expect(users.map(name)).toEqual(["components/approval.tsx"]);
  });

  // Neither a model's words nor someone else's have a way in: what fills the frame is the card's payload, which code
  // writes from the real action. What is beside a card may hold a passage, or what you wrote
  it("is filled by the Inbox's approvals alone, from nothing but the payload", () => {
    const fillers = files(src).filter((path) =>
      read(path).includes('from "@/components/approval"'),
    );
    expect(fillers.map(name).sort()).toEqual([
      "gallery/data.ts",
      "gallery/parts-decide.tsx",
      "routes/inbox/approve-card.tsx",
    ]);
    const filler = code(read(join(src, "routes/inbox/approve-card.tsx")));
    expect(filler).not.toMatch(/\bbeside(Of)?\b|passage|dangerouslySetInnerHTML/);
    expect(code(read(join(src, "components/injection.tsx")))).not.toMatch(
      /Markdown|ApprovalCard|dangerouslySetInnerHTML/,
    );
  });

  it("is styled in components.css only", () => {
    const styled = files(src).filter(
      (path) => path.endsWith(".css") && /\.approval(?![\w-])/.test(read(path)),
    );
    expect(styled.map(name)).toEqual(["styles/components.css"]);
  });
});

// The components' own code: not the gallery, whose invented data has a calendar's own colors
const COMPONENTS = files(src).filter((path) =>
  /^(components|pencil)\/|^styles\/(components|screens|plan|today|chats|capture|brain|sources|added)\.css$/.test(
    name(path),
  ),
);

const RAW: [string, RegExp][] = [
  [
    "a color",
    /#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch|oklab|lab|lch)\(|\b(white|black|red|green|blue|gray|grey)\b(?![\w-])/i,
  ],
  ["a duration", /\b\d+(\.\d+)?m?s\b(?![\w-])|\b(duration|delay)\s*:\s*\d/],
  ["a timer's raw length", /setTimeout\([^,]+,\s*\d/],
  ["an easing", /\b(ease|ease-in|ease-out|ease-in-out|linear)\b(?![\w-])|cubic-bezier\(/],
];

describe("the components' CSS and code", () => {
  it.each(RAW)("hold no raw value for %s", (_, pattern) => {
    const found = COMPONENTS.flatMap((path) =>
      code(read(path))
        .split("\n")
        .filter((line) => pattern.test(line.replace(/var\(--[\w-]+\)/g, "")))
        .map((line) => `${name(path)}: ${line.trim()}`),
    );
    expect(found).toEqual([]);
  });

  it("set fonts with their tokens only", () => {
    const fonts = COMPONENTS.filter((path) => path.endsWith(".css")).flatMap((path) =>
      [...read(path).matchAll(/font(-family)?\s*:\s*([^;]+);/g)]
        .map((match) => match[2] ?? "")
        .filter((value) => value !== "inherit" && !/var\(--font-[\w-]+\)$/.test(value.trim()))
        .map((value) => `${name(path)}: ${value}`),
    );
    expect(fonts).toEqual([]);
  });
});

// The assistant's name is the theme's (D61): copy takes it from `useAssistant`, and only Jess's own default and the
// screens shown before sign-in, which never load a theme, spell "Jess"
describe("the assistant's name", () => {
  const BEFORE_SIGN_IN = [
    // The names of the calendar and the label at Google, whatever the theme
    "lib/jess-calendar.ts",
    "lib/theme.ts",
    "routes/setup/sign-in-step.tsx",
    "routes/sign-in.tsx",
  ];
  const copy = files(src).filter(
    (path) => !path.endsWith(".css") && !/^(gallery|test)\/|^api\/schema\.ts$/.test(name(path)),
  );

  it("is never written as Jess in the app's copy", () => {
    const found = copy.filter((path) => /(?<![\w-])Jess(?![\w-])/.test(code(read(path))));
    expect(found.map(name).sort()).toEqual(BEFORE_SIGN_IN);
  });
});
