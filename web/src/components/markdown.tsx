// Text Jess writes, as Markdown (D48): paragraphs, line breaks, lists, headings, tables, bold, italics, code and links. It becomes React
// elements, never HTML: whatever the text holds, a tag in it is shown as its characters and nothing in it runs. A link
// is one only to an http or https address; any other is its text.

import { Fragment, type ReactNode } from "react";

import { INLINE } from "@/lib/markdown";

const BULLET = /^\s*[-*]\s+/;
const NUMBER = /^\s*\d+[.)]\s+/;
const HEADING = /^#{1,6}\s+/;
// The line under a table's heads
const RULE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

function link(text: string, href: string, key: number): ReactNode {
  if (!/^https?:\/\//i.test(href)) return text;
  return (
    <a key={key} className="link" href={href} rel="noopener noreferrer" target="_blank">
      {text}
    </a>
  );
}

function inline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let at = 0;
  for (const match of text.matchAll(INLINE)) {
    const [whole, code, bold, star, under, label, href] = match;
    if (match.index > at) nodes.push(text.slice(at, match.index));
    const key = match.index;
    if (code !== undefined) nodes.push(<code key={key}>{code}</code>);
    else if (bold !== undefined) nodes.push(<strong key={key}>{inline(bold)}</strong>);
    else if (star !== undefined || under !== undefined)
      nodes.push(<em key={key}>{inline(star ?? under ?? "")}</em>);
    else nodes.push(link(label ?? "", href ?? "", key));
    at = match.index + whole.length;
  }
  if (at < text.length) nodes.push(text.slice(at));
  return nodes;
}

function lines(block: string[]): ReactNode[] {
  return block.flatMap((line, i) =>
    i ? [<br key={`b${String(i)}`} />, ...inline(line)] : inline(line),
  );
}

const isTable = ([heads = "", rule = ""]: string[]) => heads.includes("|") && RULE.test(rule);

/** A row's cells: a bar that is part of one is written `\\|`. */
const cells = (row: string) =>
  row
    .trim()
    .replace(/^\||(?<!\\)\|$/g, "")
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replaceAll("\\|", "|"));

function table([heads = "", , ...rows]: string[], key: number): ReactNode {
  const names = cells(heads);
  return (
    <div key={key} className="md-table">
      <table>
        <thead>
          <tr>
            {names.map((name, i) => (
              <th key={i}>{inline(name)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => {
            const said = cells(row);
            return (
              <tr key={i}>
                {names.map((_, at) => (
                  <td key={at} className="num">
                    {inline(said[at] ?? "")}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function blockOf(block: string[], key: number): ReactNode {
  const [first = ""] = block;
  if (HEADING.test(first)) return <h3 key={key}>{inline(first.replace(HEADING, ""))}</h3>;
  if (isTable(block)) return table(block, key);
  for (const [marker, List] of [
    [BULLET, "ul"],
    [NUMBER, "ol"],
  ] as const) {
    if (block.every((line) => marker.test(line)))
      return (
        <List key={key} className="m-0 pl-5 grid gap-1">
          {block.map((line, i) => (
            <li key={i}>{inline(line.replace(marker, ""))}</li>
          ))}
        </List>
      );
  }
  return <p key={key}>{lines(block)}</p>;
}

/** A heading and a table each stand alone, also with no empty line around them. */
function apart(block: string[]): string[][] {
  const at = block.findIndex((line, i) => HEADING.test(line) || isTable(block.slice(i, i + 2)));
  const found = block[at];
  if (found === undefined) return [block];
  const more = block.findIndex((line, i) => i > at && !line.includes("|"));
  const end = HEADING.test(found) ? at + 1 : more < 0 ? block.length : more;
  const [before, after] = [block.slice(0, at), block.slice(end)];
  return [
    ...(before.length ? [before] : []),
    block.slice(at, end),
    ...(after.length ? apart(after) : []),
  ];
}

const isPlain = (block: string[]) =>
  !HEADING.test(block[0] ?? "") &&
  !isTable(block) &&
  !block.some((line) => BULLET.test(line) || NUMBER.test(line));

function blocks(text: string): string[][] {
  return text
    .trim()
    .split(/\n\s*\n/)
    .map((block) => block.split("\n").map((line) => line.trimEnd()))
    .flatMap(apart);
}

/** Markdown as elements: one paragraph is its text alone, to sit inside a line; more are blocks in a grid. */
export function Markdown({ text, className }: { text: string; className?: string | undefined }) {
  const all = blocks(text);
  const only = all[0];
  if (all.length === 1 && only && isPlain(only)) {
    return className ? <p className={className}>{lines(only)}</p> : <>{lines(only)}</>;
  }
  return (
    <div className={["grid gap-2", className].filter(Boolean).join(" ")}>
      {all.map((block, i) => (
        <Fragment key={i}>{blockOf(block, i)}</Fragment>
      ))}
    </div>
  );
}
