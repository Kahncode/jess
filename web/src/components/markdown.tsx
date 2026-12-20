// Text Jess writes, as Markdown (D48): paragraphs, line breaks, lists, bold, italics, code and links. It becomes React
// elements, never HTML: whatever the text holds, a tag in it is shown as its characters and nothing in it runs. A link
// is one only to an http or https address; any other is its text.

import { Fragment, type ReactNode } from "react";

import { INLINE } from "@/lib/markdown";

const BULLET = /^\s*[-*]\s+/;
const NUMBER = /^\s*\d+[.)]\s+/;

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

function blockOf(block: string[], key: number): ReactNode {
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

function blocks(text: string): string[][] {
  return text
    .trim()
    .split(/\n\s*\n/)
    .map((block) => block.split("\n").map((line) => line.trimEnd()));
}

/** Markdown as elements: one paragraph is its text alone, to sit inside a line; more are blocks in a grid. */
export function Markdown({ text, className }: { text: string; className?: string | undefined }) {
  const all = blocks(text);
  const only = all[0];
  if (all.length === 1 && only && !only.some((l) => BULLET.test(l) || NUMBER.test(l))) {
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
