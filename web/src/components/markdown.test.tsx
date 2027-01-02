import { render } from "@testing-library/react";
import { expect, it } from "vitest";

import { Markdown, MarkdownLine } from "@/components/markdown";
import { PageLinks } from "@/components/page-links";
import { plainLine, plainPassage, plainText } from "@/lib/markdown";

const link = (href: string, text = href) =>
  `<a class="link" href="${href}" rel="noopener noreferrer" target="_blank">${text}</a>`;
const DONE = '<svg class="icon" aria-hidden="true"><use href="#check"></use></svg>';

it.each([
  ["max_open_tasks is 3", "max_open_tasks is 3"],
  ["**Bold**, *italic*, ~~late~~", "<strong>Bold</strong>, <em>italic</em>, <del>late</del>"],
  ["One\nTwo\\\nThree", "One<br>Two<br>Three"],
  ["See https://jess.example/a.", `See ${link("https://jess.example/a")}.`],
  ["[Docs][1]\n\n[1]: https://jess.example", link("https://jess.example", "Docs")],
  ["![A *cat*](https://jess.example/c.png)", link("https://jess.example/c.png", "A cat")],
  ["![](https://jess.example/c.png)", link("https://jess.example/c.png", "Image")],
  ["a <b>tag</b> with *marks*", "a &lt;b&gt;tag&lt;/b&gt; with <em>marks</em>"],
  ["<div>\n*in it*\n</div>", "&lt;div&gt;<br><em>in it</em><br>&lt;/div&gt;"],
  ["[[Marta]] and `[[Marta]]`", "[[Marta]] and <code>[[Marta]]</code>"],
])("draws %j, one paragraph, as its text alone", (text, html) => {
  const { container } = render(<Markdown text={text} />);
  expect(container.innerHTML).toBe(html);
});

it.each([
  ["# One\n### Three", "<h3>One</h3><h4>Three</h4>"],
  ["- a\n  - b\n- c", "<ul><li>a<ul><li>b</li></ul></li><li>c</li></ul>"],
  ["3. a\n4. b", '<ol start="3"><li>a</li><li>b</li></ol>'],
  [
    "- [x] a\n- [ ] b",
    `<ul><li class="task"><span class="box" role="img" aria-label="Done">${DONE}</span><div>a</div></li>` +
      '<li class="task"><span class="box" role="img" aria-label="Not done"></span><div>b</div></li></ul>',
  ],
  ["> Quoted\n> twice", "<blockquote><p>Quoted<br>twice</p></blockquote>"],
  ["```\n<b>*x*</b>\n```", "<pre><code>&lt;b&gt;*x*&lt;/b&gt;</code></pre>"],
  [
    "| Train | Price |\n|---|--:|\n| A \\| B |",
    '<div class="table-scroll"><table><thead><tr><th>Train</th><th style="text-align: right;">Price</th></tr></thead>' +
      '<tbody><tr><td>A | B</td><td style="text-align: right;"></td></tr></tbody></table></div>',
  ],
])("draws %j as blocks", (text, html) => {
  const { container } = render(<Markdown text={text} />);
  expect(container.innerHTML).toBe(`<div class="md">${html}</div>`);
});

const HOSTILE = [
  "<script>window.hacked = true</script>",
  '<img src="https://evil.example/x.png" onerror="window.hacked = true">',
  '<a href="javascript:window.hacked = true" onclick="window.hacked = true">click</a>',
  "[run](javascript:window.hacked=true) [data](data:text/html,<b>x</b>) [here](/api/sign-out)",
  "[tab](<java\tscript:window.hacked=true>) [named][bad] <javascript:window.hacked=true>",
  "![tracker](https://evil.example/pixel.gif) ![run](javascript:window.hacked=true)",
  '<iframe src="https://evil.example"></iframe><style>body{display:none}</style>',
  "[mail](mailto:marta@contoso.example)",
  "[bad]: javascript:window.hacked=true",
].join("\n\n");

// A text is from you, from Jess or from what it read: nothing in it may run, load or write HTML
it("never runs, embeds or loads anything, and opens only web and mail links", () => {
  const { container } = render(<Markdown text={HOSTILE} />);
  expect(
    container.querySelectorAll("script, img, iframe, style, object, embed, input"),
  ).toHaveLength(0);
  const attributes = [...container.querySelectorAll("*")].flatMap((each) =>
    each.getAttributeNames(),
  );
  expect(attributes.filter((name) => name.startsWith("on"))).toEqual([]);
  const links = [...container.querySelectorAll("a")];
  expect(links.filter((a) => !/^(https?|mailto):$/.test(a.protocol))).toEqual([]);
  expect(links.map((a) => a.textContent)).toEqual(expect.arrayContaining(["tracker", "mail"]));
  expect(links.map((a) => a.textContent)).not.toEqual(
    expect.arrayContaining([expect.stringMatching(/^(run|data|here|tab|named)$/)]),
  );
  for (const tag of ["<script>window.hacked = true</script>", "<iframe src=", "</style>"])
    expect(container).toHaveTextContent(tag);
  expect((window as { hacked?: boolean }).hacked).toBeUndefined();
});

it("reads a page of the Brain by its name, never inside code", () => {
  const { container } = render(
    <PageLinks value={new Map([["people/Marta", null]])}>
      <MarkdownLine text="2026. Ask [[people/Marta|her]], `[[Marta]]`" />
    </PageLinks>,
  );
  expect(container.innerHTML).toBe("2026. Ask her, <code>[[Marta]]</code>");
});

it("marks the blocks another version doesn't have", () => {
  const { container } = render(
    <Markdown
      page
      text={"Same\n\n- mine\n\nSame too"}
      other={"Same\r\n\r\n- theirs\r\n\r\nSame too"}
    />,
  );
  expect([...container.querySelectorAll("ins")].map((each) => each.innerHTML)).toEqual([
    "<ul><li>mine</li></ul>",
  ]);
});

it("gives the words alone for a row", () => {
  expect(
    plainText("## Thursday\nneeds **no travel**,\n[see](https://x.example) `max_open_tasks`"),
  ).toBe("Thursday needs no travel, see max_open_tasks");
  expect(plainLine("2026. Ask [[people/Marta|her]], *not* `[[Tom]]`")).toBe(
    "2026. Ask her, not [[Tom]]",
  );
  expect(plainPassage("## Facts\n- Ask [[people/Marta|her]]\n- *Opens* at ten")).toBe(
    "Facts Ask her Opens at ten",
  );
});
