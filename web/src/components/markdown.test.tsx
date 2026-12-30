import { render } from "@testing-library/react";
import { expect, it } from "vitest";

import { Markdown } from "@/components/markdown";
import { plainText } from "@/lib/markdown";

it.each([
  ["**Bold** and *italic*, `code`", "<strong>Bold</strong> and <em>italic</em>, <code>code</code>"],
  ["One\nTwo", "One<br>Two"],
  [
    "First\n\n- a\n- b",
    '<div class="grid gap-2"><p>First</p><ul class="m-0 pl-5 grid gap-1"><li>a</li><li>b</li></ul></div>',
  ],
  [
    "[Docs](https://jess.example/a)",
    '<a class="link" href="https://jess.example/a" rel="noopener noreferrer" target="_blank">Docs</a>',
  ],
  [
    "### Going *out*\n| Train | Price |\n|---|:--|\n| **08:10** | A \\| B |\n| 09:40 |\nAll of them",
    '<div class="grid gap-2"><h3>Going <em>out</em></h3>' +
      '<div class="md-table"><table><thead><tr><th>Train</th><th>Price</th></tr></thead><tbody>' +
      '<tr><td class="num"><strong>08:10</strong></td><td class="num">A | B</td></tr>' +
      '<tr><td class="num">09:40</td><td class="num"></td></tr></tbody></table></div><p>All of them</p></div>',
  ],
  ["2 | 3\nnot a table", "2 | 3<br>not a table"],
  ["[Run](javascript:alert(1))", "Run"],
  ["<b>tag</b>", "&lt;b&gt;tag&lt;/b&gt;"],
])("writes %j as elements", (text, html) => {
  const { container } = render(<Markdown text={text} />);
  expect(container.innerHTML).toBe(html);
});

it("gives the words alone for a row", () => {
  expect(plainText("Thursday needs **no travel**,\n[see](https://x.example) `code`")).toBe(
    "Thursday needs no travel, see code",
  );
});
