// Every Markdown text in the app, drawn (D211): what you wrote, and what Jess did. Its tree (lib/markdown.ts) becomes a
// fixed set of React elements, never HTML: whatever the text holds, a tag in it is its characters and nothing in it
// runs or loads. Words of outside sources never come here: they stay plain text.

import { Link } from "@tanstack/react-router";
import type { AlignType, List, ListItem, PhrasingContent, Table } from "mdast";
import { Fragment, type ReactNode, use, useMemo } from "react";

import { Icon } from "@/components/icon";
import { PageLinks } from "@/components/page-links";
import { type BlockNode, blocksOf, lineOf, type PageName, withPages } from "@/lib/markdown";

const SAFE_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);

/** The address, if it is one a link may open: never `javascript:`, `data:` or a relative path. */
function safeHref(href: string): string | null {
  try {
    return SAFE_PROTOCOLS.has(new URL(href).protocol) ? href : null;
  } catch {
    return null;
  }
}

function Away({ href, children }: { href: string; children: ReactNode }) {
  const safe = safeHref(href);
  if (safe === null) return children;
  return (
    <a className="link" href={safe} rel="noopener noreferrer" target="_blank">
      {children}
    </a>
  );
}

/** A page of the Brain, inside the app. Within another link, which can hold none, it is its name alone. */
function PageLink({ page, within }: { page: PageName; within: boolean }) {
  const pages = use(PageLinks);
  if (!pages) return page.whole;
  const path = pages.get(page.name);
  if (!path || within) return page.shown;
  return (
    <Link className="link" to="/brain" search={{ open: path }}>
      {page.shown}
    </Link>
  );
}

/** Words as typed: a line break is a new line. */
function Words({ text, within }: { text: string; within: boolean }) {
  return text.split("\n").map((line, i) => (
    <Fragment key={i}>
      {i > 0 && <br />}
      {withPages(line).map((part, at) =>
        typeof part === "string" ? part : <PageLink key={at} page={part} within={within} />,
      )}
    </Fragment>
  ));
}

const MARKS = { strong: "strong", emphasis: "em", delete: "del" } as const;

/** The marks of a line. `within`: inside a link. */
function Marks({ nodes, within = false }: { nodes: PhrasingContent[]; within?: boolean }) {
  return nodes.map((node, key) => {
    switch (node.type) {
      case "text":
        return <Words key={key} text={node.value} within={within} />;
      case "inlineCode":
        return <code key={key}>{node.value}</code>;
      case "break":
        return <br key={key} />;
      case "strong":
      case "emphasis":
      case "delete": {
        const Mark = MARKS[node.type];
        return (
          <Mark key={key}>
            <Marks nodes={node.children} within={within} />
          </Mark>
        );
      }
      case "link":
        return (
          <Away key={key} href={node.url}>
            <Marks nodes={node.children} within />
          </Away>
        );
      case "image": {
        const name = node.alt?.trim() ? node.alt : "Image";
        return within ? (
          name
        ) : (
          <Away key={key} href={node.url}>
            {name}
          </Away>
        );
      }
      default:
        return null;
    }
  });
}

/** What an item of a list holds: its words alone, unless empty lines set its parts apart. */
function Inside({ item }: { item: ListItem }) {
  return item.children.map((node, i) =>
    node.type === "paragraph" && !item.spread ? (
      <Marks key={i} nodes={node.children} />
    ) : (
      <Shown key={i} node={node as BlockNode} />
    ),
  );
}

/** A checkbox is only shown: a step to tick is a subtask. */
function Item({ item }: { item: ListItem }) {
  if (typeof item.checked !== "boolean")
    return (
      <li>
        <Inside item={item} />
      </li>
    );
  return (
    <li className="task">
      <span className="box" role="img" aria-label={item.checked ? "Done" : "Not done"}>
        {item.checked && <Icon name="check" />}
      </span>
      <div>
        <Inside item={item} />
      </div>
    </li>
  );
}

function Items({ list }: { list: List }) {
  const items = list.children.map((item, i) => <Item key={i} item={item} />);
  return list.ordered ? <ol start={list.start ?? 1}>{items}</ol> : <ul>{items}</ul>;
}

const aligned = (align: AlignType | undefined) => (align ? { textAlign: align } : undefined);

function Grid({ table: { align, children } }: { table: Table }) {
  const [head, ...rows] = children;
  const names = head?.children ?? [];
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {names.map((cell, i) => (
              <th key={i} style={aligned(align?.[i])}>
                <Marks nodes={cell.children} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r}>
              {names.map((_, i) => (
                <td key={i} style={aligned(align?.[i])}>
                  <Marks nodes={row.children[i]?.children ?? []} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Shown({ node }: { node: BlockNode }) {
  switch (node.type) {
    case "paragraph":
      return (
        <p>
          <Marks nodes={node.children} />
        </p>
      );
    case "heading": {
      const Heading = node.depth <= 2 ? "h3" : "h4";
      return (
        <Heading>
          <Marks nodes={node.children} />
        </Heading>
      );
    }
    case "list":
      return <Items list={node} />;
    case "table":
      return <Grid table={node} />;
    case "blockquote":
      return (
        <blockquote>
          {node.children.map((child, i) => (
            <Shown key={i} node={child as BlockNode} />
          ))}
        </blockquote>
      );
    case "code":
      return (
        <pre>
          <code>{node.value}</code>
        </pre>
      );
    case "thematicBreak":
      return <hr />;
    default:
      return null;
  }
}

export interface MarkdownProps {
  text: string;
  className?: string | undefined;
  /** A text that stands by itself, such as notes: blocks, also when it is one paragraph. */
  page?: boolean | undefined;
  /** Another version of a page: each block this one doesn't share with it is marked. */
  other?: string | undefined;
}

/** A text in Markdown: one paragraph is its text alone, to sit inside a line; more are blocks. */
export function Markdown({ text, className, page, other }: MarkdownProps) {
  const blocks = useMemo(() => blocksOf(text), [text]);
  const theirs = useMemo(
    () => (other === undefined ? null : new Set(blocksOf(other).map(({ source }) => source))),
    [other],
  );
  const only = blocks.length === 1 ? blocks[0]?.node : undefined;
  if (!page && only?.type === "paragraph") {
    const words = <Marks nodes={only.children} />;
    return className ? <p className={className}>{words}</p> : words;
  }
  return (
    <div className={className ? `md ${className}` : "md"}>
      {blocks.map(({ node, source }, i) =>
        theirs && !theirs.has(source) ? (
          <ins key={i}>
            <Shown node={node} />
          </ins>
        ) : (
          <Shown key={i} node={node} />
        ),
      )}
    </div>
  );
}

/** One line of a page, such as a fact, with its marks: never a list, a heading or another block. */
export function MarkdownLine({ text }: { text: string }) {
  return <Marks nodes={useMemo(() => lineOf(text), [text])} />;
}
