// The pages of the web a reply is from, under it (daily-4-chats.js, "Reported back"): "From trains.example and
// rail.example, today 09:50". A page's title is someone else's words: shown as they are, never read as Markdown.

import { Fragment } from "react";

import { spokenWhen } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";
import type { Message } from "./data";

type Page = Message["pages"][number];

interface Source {
  key: string;
  /** Its site, or its title when the reply is from several pages of that site. */
  text: string;
  /** What the text leaves out: its title, or its site. */
  more: string;
  /** null: not a page of the web, so nothing opens it. */
  href: string | null;
}

/** An address of the web, read; null for any other. */
function webAddress(address: string): URL | null {
  const url = URL.canParse(address) ? new URL(address) : null;
  return url && /^https?:$/.test(url.protocol) ? url : null;
}

const siteOf = (url: URL) => url.hostname.replace(/^www\./, "");

function sourcesOf(pages: readonly Page[]): Source[] {
  const read = pages.map((page) => ({ ...page, url: webAddress(page.address) }));
  const many = (same: (other: (typeof read)[number]) => boolean) => read.filter(same).length > 1;
  return read.map(({ address, title, url }) => {
    if (!url) return { key: address, text: title || address, more: "", href: null };
    const site = siteOf(url);
    const source = { key: address, href: url.href };
    if (!many((other) => other.url !== null && siteOf(other.url) === site))
      return { ...source, text: site, more: title };
    // Two pages can have one title: their addresses tell them apart
    const named = title && !many((other) => other.title === title);
    return { ...source, text: named ? title : `${site}${url.pathname}${url.search}`, more: site };
  });
}

function SourceLink({ source: { text, more, href } }: { source: Source }) {
  if (!href) return text;
  return (
    <a
      className="link"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      title={more || undefined}
      aria-label={more ? `${text}: ${more}` : undefined}
    >
      {text}
    </a>
  );
}

export function Sources({ pages }: { pages: readonly Page[] }) {
  const format = useFormat();
  const last = pages.at(-1);
  if (!last) return null;
  const sources = sourcesOf(pages);
  const between = (i: number) => (i === 0 ? "" : i === sources.length - 1 ? " and " : ", ");
  return (
    <p className="small muted wrap-anywhere">
      From{" "}
      {sources.map((source, i) => (
        <Fragment key={source.key}>
          {between(i)}
          <SourceLink source={source} />
        </Fragment>
      ))}
      , <span className="num">{spokenWhen(format, last.read_at)}</span>
    </p>
  );
}
