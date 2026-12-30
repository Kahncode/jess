// The setup guides (features §18c, tech §5.6): words, links and a test, never a picture, and never instructions kept on a
// code host, away from the fields.
import { expect, it } from "vitest";

import { GUIDES } from "@/guides/all";
import type { Guide } from "@/guides/guide";

const IMAGE =
  /\.(png|jpe?g|gif|webp|svg|avif)\b|data:image|<img|<svg|<picture|!\[|background-image/i;
const CODE_HOST =
  /\b(github|gitlab|bitbucket|codeberg|gitea|sourcehut)\.(com|org|io)\b|\bgithubusercontent\.com|\bsr\.ht\b/i;

const sources = Object.entries(
  import.meta.glob<string>("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }),
)
  .map(([path, text]) => ({ name: path.replace(/^\.\//, "guides/").replace(/^\.\.\//, ""), text }))
  .filter(({ name }) => !/\.test\.tsx?$/.test(name));

function problemsOf(guide: Guide): string[] {
  const problems = "problems" in guide.test ? Object.values(guide.test.problems) : [];
  const links = [
    ...guide.steps.flatMap((step) => [step.line ?? [], step.then ?? []]),
    ...problems.map(({ note }) => note),
  ]
    .flat()
    .flatMap((part) => (typeof part === "string" ? [] : [part.href]));
  return [
    ...(IMAGE.test(JSON.stringify(guide)) ? ["it holds an image"] : []),
    ...links.filter((href) => !href.startsWith("https://")).map((href) => `${href} isn't HTTPS`),
    ...links.filter((href) => CODE_HOST.test(href)).map((href) => `${href} is on a code host`),
    ...problems
      .filter(({ step, note, again }) => {
        const parts = typeof note === "string" ? [note] : note;
        const says = parts.some(
          (part) => typeof part !== "string" || part.includes(`step ${String(step)}`),
        );
        return !guide.steps[step - 1] || !(says || again);
      })
      .map(({ text }) => `"${text}" doesn't lead to the step that fixes it`),
  ];
}

it.each(GUIDES.map((guide) => [guide.id, guide] as const))("%s keeps the rules", (_, guide) => {
  expect(problemsOf(guide)).toEqual([]);
});

it("finds what breaks them", () => {
  const broken: Guide = {
    id: "broken",
    name: "Broken",
    steps: [
      { title: "Look", line: ["As in ", { text: "this", href: "https://github.com/a/b/wiki" }] },
      { title: "See https://example.com/step.png" },
    ],
    test: { button: "Test", checks: {}, problems: { odd: { text: "Odd", note: "Try", step: 3 } } },
  };
  expect(problemsOf(broken)).toHaveLength(3);
});

it("draws them with no image, and no screen sends you to a code host", () => {
  const drawing = sources.filter(({ name }) => /^guides\/|^components\/guide\.tsx$/.test(name));
  expect(drawing.length).toBeGreaterThan(2);
  expect(drawing.filter(({ text }) => IMAGE.test(text)).map(({ name }) => name)).toEqual([]);
  expect(sources.filter(({ text }) => CODE_HOST.test(text)).map(({ name }) => name)).toEqual([]);
});
