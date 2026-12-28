// When you were last in touch with a person (jess-brain-2-forms.js): the last three, then all of them, read further back
// as you scroll. An email's subject and a meeting's name are anyone's words: they are text here, never markup.

import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { OutsideLink } from "@/components/outside-link";
import { useFormat } from "@/shell/format";
import { type Contact, contactWords, historyQuery, onceEach } from "./data";

const FIRST = 3;

/** At the list's end: it reads further back as it comes into view, and by a press. */
function Older({ busy, failed, onMore }: { busy: boolean; failed: boolean; onMore: () => void }) {
  const end = useRef<HTMLDivElement>(null);
  const seen = useEffectEvent(onMore);
  const waits = busy || failed;
  useEffect(() => {
    if (!end.current || waits || !("IntersectionObserver" in window)) return;
    const watching = new IntersectionObserver((entries) => {
      if (entries.some(({ isIntersecting }) => isIntersecting)) seen();
    });
    watching.observe(end.current);
    return () => {
      watching.disconnect();
    };
  }, [waits]);
  return (
    <div ref={end}>
      <Button
        small
        action="show"
        aria-disabled={busy || undefined}
        onClick={() => {
          if (!busy) onMore();
        }}
      >
        Show older ones
      </Button>
      {failed && (
        <p className="small muted" role="alert">
          I couldn&apos;t read the older ones. Try again.
        </p>
      )}
    </div>
  );
}

function ContactLine({ contact, name }: { contact: Contact; name: string }) {
  const { main, note } = contactWords(useFormat(), name, contact);
  return (
    <Line
      main={main}
      note={note}
      end={
        <OutsideLink href={contact.link} label={`Open: ${main}, ${note}`}>
          Open
        </OutsideLink>
      }
    />
  );
}

export function History({ id, name }: { id: string; name: string }) {
  const [all, setAll] = useState(false);
  const read = useInfiniteQuery(historyQuery(id));
  if (!read.data)
    return read.error && <p className="muted">I couldn&apos;t read when you spoke.</p>;
  const contacts = onceEach(read.data.pages.flatMap((page) => page.contacts));
  if (!contacts.length)
    return <p className="muted">I know of no email or meeting with them yet.</p>;
  const shown = all ? contacts : contacts.slice(0, FIRST);
  const rest = contacts.length - shown.length;
  return (
    <>
      <Lines>
        {shown.map((contact) => (
          <ContactLine key={contact.id} contact={contact} name={name} />
        ))}
      </Lines>
      {rest > 0 && (
        <div>
          <LinkButton
            onClick={() => {
              setAll(true);
            }}
          >
            {read.hasNextPage ? "Show more" : `Show ${String(rest)} more`}
          </LinkButton>
        </div>
      )}
      {all && read.hasNextPage && (
        <Older
          busy={read.isFetchingNextPage}
          failed={read.isFetchNextPageError}
          onMore={() => void read.fetchNextPage()}
        />
      )}
    </>
  );
}
