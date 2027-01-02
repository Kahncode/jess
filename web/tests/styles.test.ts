// @vitest-environment node
// The built CSS keeps every rule in a cascade layer, so a theme in none wins (tech §1.19, docs/guides/frontend-styles.md).
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import postcss, { type Node, type Root } from "postcss";
import { build, type Rolldown } from "vite";
import { beforeAll, describe, expect, it } from "vitest";

const root = fileURLToPath(new URL("..", import.meta.url));

// What a layer doesn't apply to, or can't hold
const UNLAYERED_AT_RULES = new Set(["layer", "font-face", "property"]);

let css: Root;

beforeAll(async () => {
  // The stylesheet alone, through the same plugin and minifier as the app's build
  const output = (await build({
    root,
    configFile: false,
    logLevel: "silent",
    plugins: [tailwindcss()],
    build: { write: false, rolldownOptions: { input: "src/styles/index.css" } },
  })) as Rolldown.RolldownOutput;
  const asset = output.output.find((file) => file.fileName.endsWith(".css"));
  if (asset?.type !== "asset") throw new Error("the build made no CSS");
  css = postcss.parse(String(asset.source));
}, 30_000);

function inLayer(node: Node): boolean {
  for (
    let parent = node.parent as Node | undefined;
    parent;
    parent = parent.parent as Node | undefined
  ) {
    if (parent.type === "atrule" && "name" in parent && parent.name === "layer") return true;
  }
  return false;
}

describe("the built CSS", () => {
  it("has no rule outside a cascade layer, except @font-face and @property", () => {
    const outside = css.nodes
      .filter((node) => !(node.type === "atrule" && UNLAYERED_AT_RULES.has(node.name)))
      .filter((node) => node.type !== "comment")
      .map((node) => node.toString().slice(0, 80));
    expect(outside).toEqual([]);
    expect(css.nodes.some((node) => node.type === "atrule" && node.name === "font-face")).toBe(
      true,
    );
  });

  // An unlayered `:root { --accent: … }` beats every layered declaration of it, in both modes, whatever their
  // specificity; and the utility reads the variable itself, so it follows
  it("lets an unlayered --accent change a utility that uses the accent", () => {
    const accents: { layered: boolean; important: boolean }[] = [];
    css.walkDecls("--accent", (decl) => {
      accents.push({ layered: inLayer(decl), important: decl.important === true });
    });
    expect(accents.length).toBeGreaterThanOrEqual(2); // light and dark
    expect(accents).toEqual(accents.map(() => ({ layered: true, important: false })));

    const utility: string[] = [];
    css.walkRules(".decoration-accent", (rule) => {
      rule.walkDecls("text-decoration-color", (decl) => {
        utility.push(decl.value);
      });
    });
    expect(utility).toContain("var(--accent)");
  });

  // A theme wins whatever its specificity when Jess's declarations of what it sets are all in a layer and none is
  // !important, but the reduced-motion rule, which must beat a theme (§1.19). Checked for each property the test theme
  // sets: colors and fonts through their tokens, the pencil hidden, its own animation on a done item.
  it("lets an unlayered theme change colors and fonts, hide the pencil and animate a done item", () => {
    const theme = postcss.parse(
      readFileSync(new URL("fixtures/theme.css", import.meta.url), "utf8"),
    );
    const values = new Map<string, string>();
    theme.walkDecls((decl) => {
      if (decl.parent?.type === "rule" && decl.parent.parent?.type !== "atrule") {
        values.set(decl.prop, decl.value);
      }
    });
    const properties = new Set(values.keys());
    expect([...properties]).toEqual(
      expect.arrayContaining(["--accent", "--font-body", "display", "animation"]),
    );

    const blocking: string[] = [];
    css.walkDecls((decl) => {
      const property = decl.prop === "animation-duration" ? "animation" : decl.prop;
      // An !important that sets what the theme sets, such as preflight's `[hidden] { display: none }`, changes nothing
      if (!properties.has(property) || values.get(property) === decl.value) return;
      if (!inLayer(decl) || (decl.important && !inReducedMotion(decl))) {
        blocking.push(`${decl.parent?.toString().slice(0, 60) ?? ""}: ${decl.toString()}`);
      }
    });
    expect(blocking).toEqual([]);

    // The pencil is drawn as .pencil and .dust, which the theme's selector reaches, and uses the accent's variable
    const pencil: string[] = [];
    css.walkRules(/\.pencil(?![\w-])/, (rule) => {
      rule.walkDecls("stroke", (decl) => {
        pencil.push(decl.value);
      });
    });
    expect(pencil).toContain("var(--accent)");
  });
});

function inReducedMotion(node: Node): boolean {
  for (
    let parent = node.parent as Node | undefined;
    parent;
    parent = parent.parent as Node | undefined
  ) {
    if (parent.type === "atrule" && "params" in parent && String(parent.params).includes("reduce"))
      return true;
    if (
      parent.type === "rule" &&
      "selector" in parent &&
      /data-motion="?reduced/.test(String(parent.selector))
    ) {
      return true;
    }
  }
  return false;
}
