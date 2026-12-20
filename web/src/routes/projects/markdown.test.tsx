// Notes are text from you, from Jess or from outside content: nothing in them may run, load or write HTML.

import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Markdown } from "@/routes/projects/markdown";

const HOSTILE = [
  "<script>window.hacked = true</script>",
  '<img src="https://evil.example/x.png" onerror="window.hacked = true">',
  '<a href="javascript:window.hacked = true" onclick="window.hacked = true">click</a>',
  "[run](javascript:window.hacked=true) [data](data:text/html,<b>x</b>) [here](/api/sign-out)",
  "![tracker](https://evil.example/pixel.gif)",
  '<iframe src="https://evil.example"></iframe><style>body{display:none}</style>',
].join("\n\n");

describe("notes in Markdown", () => {
  it("never runs, embeds or loads anything, and opens only web and mail links", () => {
    const { container } = render(<Markdown text={HOSTILE} />);
    expect(container.querySelectorAll("script, img, iframe, style, object, embed")).toHaveLength(0);
    const attributes = [...container.querySelectorAll("*")].flatMap((element) =>
      element.getAttributeNames(),
    );
    expect(attributes.filter((name) => name.startsWith("on"))).toEqual([]);
    const links = [...container.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(links).toEqual(["https://evil.example/pixel.gif"]);
    // The tags are shown as the text they are
    expect(container).toHaveTextContent("<script>window.hacked = true</script>");
    expect((window as { hacked?: boolean }).hacked).toBeUndefined();
  });

  it("shows headings, lists, tables, quotes, code, marks and links", () => {
    const text = [
      "## First step",
      "Two quotes are **in**, one is *cheaper*: see [the forum](https://forum.example/boilers).",
      "- Ask `Tom`\n- Call the bank",
      "1. One\n2. Two",
      "| | First | Second |\n| - | - | - |\n| Guarantee | 2 years | 5 years |",
      "> Quoted",
      "```\nfn()\n```",
    ].join("\n\n");
    const { container } = render(<Markdown text={text} />);
    const shape = [...(container.firstElementChild?.children ?? [])].map((e) => e.tagName);
    expect(shape).toEqual(["H3", "P", "UL", "OL", "DIV", "BLOCKQUOTE", "PRE"]);
    expect(container.querySelector("strong")).toHaveTextContent("in");
    expect(container.querySelector("a")).toHaveAttribute("rel", "noopener noreferrer");
    expect([...container.querySelectorAll("td")].map((td) => td.textContent)).toEqual([
      "Guarantee",
      "2 years",
      "5 years",
    ]);
  });
});
