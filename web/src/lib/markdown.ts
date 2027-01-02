// The one parser of Markdown (D211): GitHub's, without footnotes or HTML, whose tags are only their characters. From
// its tree come the elements (components/markdown.tsx), the words alone, and the words read aloud (spoken.ts).

import type { Definition, Nodes, PhrasingContent, Root, RootContent } from "mdast";
import { fromMarkdown, type Options } from "mdast-util-from-markdown";
import { gfmAutolinkLiteralFromMarkdown } from "mdast-util-gfm-autolink-literal";
import { gfmStrikethroughFromMarkdown } from "mdast-util-gfm-strikethrough";
import { gfmTableFromMarkdown } from "mdast-util-gfm-table";
import { gfmTaskListItemFromMarkdown } from "mdast-util-gfm-task-list-item";
import { gfmAutolinkLiteral } from "micromark-extension-gfm-autolink-literal";
import { gfmStrikethrough } from "micromark-extension-gfm-strikethrough";
import { gfmTable } from "micromark-extension-gfm-table";
import { gfmTaskListItem } from "micromark-extension-gfm-task-list-item";

const HTML = ["htmlFlow", "htmlText"];
// What makes a block: none in a text that is one line, where "2026. A good year" is no list
const BLOCKS = [
  ...["blockQuote", "codeFenced", "codeIndented", "definition"],
  ...["headingAtx", "list", "setextUnderline", "thematicBreak"],
];

const WHOLE: Options = {
  extensions: [
    gfmAutolinkLiteral(),
    gfmStrikethrough(),
    gfmTable(),
    gfmTaskListItem(),
    { disable: { null: HTML } },
  ],
  mdastExtensions: [
    gfmAutolinkLiteralFromMarkdown(),
    gfmStrikethroughFromMarkdown(),
    gfmTableFromMarkdown(),
    gfmTaskListItemFromMarkdown(),
  ],
};

const LINE: Options = {
  extensions: [
    gfmAutolinkLiteral(),
    gfmStrikethrough(),
    { disable: { null: [...HTML, ...BLOCKS] } },
  ],
  mdastExtensions: [gfmAutolinkLiteralFromMarkdown(), gfmStrikethroughFromMarkdown()],
};

/** `[the forum][1]` as a link to the address that `[1]: https://…` gives, and an image the same way. */
function resolved<Node extends Nodes>(node: Node, addresses: Map<string, string>): Node {
  if (!("children" in node)) return node;
  const children = node.children.map((child) => {
    if (child.type !== "linkReference" && child.type !== "imageReference")
      return resolved(child, addresses);
    const url = addresses.get(child.identifier) ?? "";
    return child.type === "imageReference"
      ? { type: "image", url, alt: child.alt }
      : { type: "link", url, children: resolved(child, addresses).children };
  });
  return { ...node, children };
}

function parse(text: string): Root {
  const tree = fromMarkdown(text, WHOLE);
  const addresses = new Map<string, string>();
  const collect = (node: Nodes) => {
    // The first of two with one name counts
    if (node.type === "definition" && !addresses.has(node.identifier))
      addresses.set(node.identifier, node.url);
    if ("children" in node) node.children.forEach(collect);
  };
  collect(tree);
  return resolved(tree, addresses);
}

export type BlockNode = Exclude<RootContent, Definition>;

export interface Block {
  node: BlockNode;
  /** As it is written in the text. */
  source: string;
}

/** A text's blocks, one after the other. */
export function blocksOf(text: string): Block[] {
  const typed = text.replace(/\r\n?/g, "\n");
  return parse(typed).children.flatMap((node) =>
    node.type === "definition"
      ? []
      : [
          {
            node,
            source: typed.slice(node.position?.start.offset, node.position?.end.offset).trim(),
          },
        ],
  );
}

/** The marks of a text that is one line, such as a fact: nothing in it is a list, a heading or another block. */
export function lineOf(text: string): PhrasingContent[] {
  return fromMarkdown(text.trim(), LINE).children.flatMap((node) =>
    node.type === "paragraph" ? node.children : [],
  );
}

export interface PageName {
  /** As typed: `[[people/Marta|her]]`. */
  whole: string;
  /** The page: `people/Marta`. */
  name: string;
  /** What is read: `her`. */
  shown: string;
}

const PAGE = /\[\[([^[\]|#\n]+)(?:#[^[\]|\n]*)?(?:\|([^[\]\n]*))?\]\]/g;

/** A text's words, and the pages of the Brain it names between them. */
export function withPages(text: string): (string | PageName)[] {
  const parts: (string | PageName)[] = [];
  let at = 0;
  for (const match of text.matchAll(PAGE)) {
    const [whole, name = "", shown = name] = match;
    if (match.index > at) parts.push(text.slice(at, match.index));
    parts.push({ whole, name: name.trim(), shown });
    at = match.index + whole.length;
  }
  if (at < text.length) parts.push(text.slice(at));
  return parts;
}

const asTyped = (text: string) => text;

/** `[[people/Marta|her]]` is "her". */
const pagesByName = (text: string) =>
  withPages(text)
    .map((each) => (typeof each === "string" ? each : each.shown))
    .join("");

function words(nodes: PhrasingContent[], say: (text: string) => string): string {
  return nodes
    .map((node) => {
      if (node.type === "text") return say(node.value);
      if (node.type === "inlineCode") return node.value;
      if (node.type === "break") return "\n";
      if (node.type === "image") return node.alt ?? "";
      return "children" in node ? words(node.children, say) : "";
    })
    .join("");
}

/** The words of each line, without a mark: one for a row of a table, its cells apart. */
function linesIn(node: Nodes, say: (text: string) => string): string[] {
  if (node.type === "paragraph" || node.type === "heading")
    return words(node.children, say).split("\n");
  if (node.type === "code") return node.value.split("\n");
  if (node.type === "tableRow")
    return [node.children.map((cell) => words(cell.children, say)).join(", ")];
  return "children" in node ? node.children.flatMap((child) => linesIn(child, say)) : [];
}

export const wordLines = (text: string): string[] => linesIn(parse(text), asTyped);

const onOneLine = (text: string) => text.replace(/\s+/g, " ").trim();

/** The words alone, for a line where marks don't fit: a row of a list. */
export const plainText = (text: string): string => onOneLine(wordLines(text).join(" "));

/** The words alone of one line of a page of the Brain, such as a fact, with the pages it names as they are read. */
export const plainLine = (text: string): string => onOneLine(words(lineOf(text), pagesByName));

/** The same of a passage of a page, which can be several lines, a heading among them. */
export const plainPassage = (text: string): string =>
  onOneLine(linesIn(parse(text), pagesByName).join(" "));
