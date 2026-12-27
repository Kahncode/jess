// Notes in Markdown (features §3): paragraphs, headings, lists, quotes, code, tables, links, bold and italic. Built as
// React elements, never as HTML: a tag in the notes is text, so nothing in them can run, and an attribute can't be
// written. A link opens only on the web or in mail; an image never loads, it is a link to its address.

import { Link } from "@tanstack/react-router";
import { type ReactNode, use } from "react";

import { PageLinks } from "./page-links";

const SAFE_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);

/** The address, if it is one a link may open: never `javascript:`, `data:` or a relative path. */
function safeHref(href: string): string | null {
  try {
    return SAFE_PROTOCOLS.has(new URL(href.trim()).protocol) ? href.trim() : null;
  } catch {
    return null;
  }
}

function link(href: string, children: ReactNode, key: number): ReactNode {
  const safe = safeHref(href);
  if (safe === null) return <span key={key}>{children}</span>;
  return (
    <a key={key} href={safe} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

/** `[[Marta]]`, or `[[people/Marta|her]]`: the page of the Brain it leads to, inside the app. */
function PageLink({ whole, name, shown }: { whole: string; name: string; shown: string }) {
  const pages = use(PageLinks);
  if (!pages) return whole;
  const path = pages.get(name.trim());
  if (!path) return shown;
  return (
    <Link className="link" to="/brain" search={{ open: path }}>
      {shown}
    </Link>
  );
}

// The earliest of these is read first: a page of the Brain, an image, a link, code, bold, italic
const INLINE =
  /\[\[([^[\]|#\n]+)(?:#[^[\]|\n]*)?(?:\|([^[\]\n]*))?\]\]|!\[([^\]]*)\]\(([^)\s]*)\)|\[([^\]]+)\]\(([^)\s]*)\)|`([^`]+)`|\*\*(.+?)\*\*|__(.+?)__|\*(.+?)\*|_(.+?)_/;

/** One line's text, with its marks. */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let rest = text;
  for (let key = 0; rest; key++) {
    const found = INLINE.exec(rest);
    if (!found) {
      out.push(rest);
      break;
    }
    if (found.index > 0) out.push(rest.slice(0, found.index));
    const [whole, page, shown, alt, src, label, href, code, bold, bold2, em, em2] = found;
    if (page !== undefined)
      out.push(<PageLink key={key} whole={whole} name={page} shown={shown ?? page} />);
    else if (src !== undefined) out.push(link(src, alt?.trim() ? alt : "Image", key));
    else if (href !== undefined) out.push(link(href, inline(label ?? ""), key));
    else if (code !== undefined) out.push(<code key={key}>{code}</code>);
    else if (bold !== undefined || bold2 !== undefined)
      out.push(<strong key={key}>{inline(bold ?? bold2 ?? "")}</strong>);
    else out.push(<em key={key}>{inline(em ?? em2 ?? "")}</em>);
    rest = rest.slice(found.index + whole.length);
  }
  return out;
}

/** One line of a page, such as a fact, with its marks. */
export function Inline({ text }: { text: string }) {
  return <>{inline(text)}</>;
}

const BULLET = /^\s*[-*+]\s+/;
const NUMBER = /^\s*\d+[.)]\s+/;
const HEADING = /^(#{1,6})\s+(.*)$/;
const FENCE = /^\s*```/;
const isTable = (line: string) => line.trim().startsWith("|");
const isQuote = (line: string) => /^\s*>/.test(line);

function starts(line: string): boolean {
  return (
    !line.trim() ||
    BULLET.test(line) ||
    NUMBER.test(line) ||
    HEADING.test(line) ||
    FENCE.test(line) ||
    isTable(line) ||
    isQuote(line)
  );
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => cell.trim());

function table(lines: string[], key: number): ReactNode {
  const [head = [], ...rest] = lines.map(cells);
  // The line under the head: | - | --- |
  const body = rest.filter((row) => !row.every((cell) => /^:?-+:?$/.test(cell)));
  return (
    <div className="p-scroll" key={key}>
      <table className="p-table">
        <thead>
          <tr>
            {head.map((cell, i) => (
              <th key={i}>{inline(cell)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((row, r) => (
            <tr key={r}>
              {row.map((cell, i) => (
                <td key={i}>{inline(cell)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Takes the lines of one block from `lines` at `at`, while `keep` holds. */
function take(lines: string[], at: number, keep: (line: string) => boolean): string[] {
  const found: string[] = [];
  for (let i = at; i < lines.length && keep(lines[i] ?? ""); i++) found.push(lines[i] ?? "");
  return found;
}

function list(items: string[], ordered: boolean, key: number): ReactNode {
  const marker = ordered ? NUMBER : BULLET;
  const children = items.map((item, i) => <li key={i}>{inline(item.replace(marker, ""))}</li>);
  return ordered ? <ol key={key}>{children}</ol> : <ul key={key}>{children}</ul>;
}

/** One block from `at`: what it shows and how many lines it took. */
function block(lines: string[], at: number, key: number): [ReactNode, number] {
  const line = lines[at] ?? "";
  if (FENCE.test(line)) {
    const code = take(lines, at + 1, (l) => !FENCE.test(l));
    return [
      <pre key={key}>
        <code>{code.join("\n")}</code>
      </pre>,
      code.length + 2,
    ];
  }
  const heading = HEADING.exec(line);
  if (heading) {
    const text = inline(heading[2] ?? "");
    return [
      (heading[1] ?? "").length <= 2 ? <h3 key={key}>{text}</h3> : <h4 key={key}>{text}</h4>,
      1,
    ];
  }
  if (isTable(line)) {
    const rows = take(lines, at, isTable);
    return [table(rows, key), rows.length];
  }
  if (isQuote(line)) {
    const quoted = take(lines, at, isQuote).map((l) => l.replace(/^\s*>\s?/, ""));
    return [<blockquote key={key}>{inline(quoted.join(" "))}</blockquote>, quoted.length];
  }
  for (const [marker, ordered] of [
    [BULLET, false],
    [NUMBER, true],
  ] as const) {
    if (!marker.test(line)) continue;
    const items = take(lines, at, (l) => marker.test(l));
    return [list(items, ordered, key), items.length];
  }
  const text = [line, ...take(lines, at + 1, (l) => !starts(l))];
  return [<p key={key}>{inline(text.map((l) => l.trim()).join(" "))}</p>, text.length];
}

interface Block {
  shown: ReactNode;
  /** Its lines in the notes. */
  source: string;
}

function blocks(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const found: Block[] = [];
  for (let at = 0; at < lines.length;) {
    if (!(lines[at] ?? "").trim()) {
      at++;
      continue;
    }
    const [shown, used] = block(lines, at, at);
    found.push({
      shown,
      source: lines
        .slice(at, at + used)
        .join("\n")
        .trim(),
    });
    at += used;
  }
  return found;
}

/**
 * The notes, shown: a fixed set of elements, whatever the text holds. With `other`, another version of them, each
 * block this one doesn't share with it is marked.
 */
export function Markdown({ text, other }: { text: string; other?: string | undefined }) {
  const theirs = other === undefined ? null : new Set(blocks(other).map((b) => b.source));
  return (
    <div className="p-doc">
      {blocks(text).map(({ shown, source }, i) =>
        theirs && !theirs.has(source) ? <ins key={`changed-${String(i)}`}>{shown}</ins> : shown,
      )}
    </div>
  );
}
