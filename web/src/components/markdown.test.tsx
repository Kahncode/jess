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
