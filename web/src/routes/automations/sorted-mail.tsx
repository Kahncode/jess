// "Your mail", in Sort new mail (jess-automations.js): each email, what came of it, and the button that says otherwise.
// Older ones are read as you scroll to them, or press for them.

import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useEffect, useRef } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import { type SortedWrites, useSortedWrites } from "@/routes/inbox/mail-data";
import { Correct } from "@/routes/inbox/mail-day";
import { outcomeWords, saidWord, whoOf } from "@/routes/inbox/mail-words";
import { timeOrWhen } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";

type Sorted = Schemas["SortedEmailView"];

const PAGE = 50;

/** One page: the newest, or those before this email. */
async function readPage(before: string | null): Promise<Sorted[]> {
  const query = { limit: PAGE, ...(before && { before }) };
  return dataOf(await api.GET("/api/mail/sorted", { params: { query } }));
}

function useSorted() {
  return useInfiniteQuery({
    queryKey: ["sorted-mail"],
    queryFn: ({ pageParam }) => readPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => (page.length < PAGE ? null : (page.at(-1)?.email_id ?? null)),
    meta: { tables: ["sorted_emails", "mail_corrections", "mail_drafts"] },
  });
}

function Row({ email, writes }: { email: Sorted; writes: SortedWrites }) {
  const format = useFormat();
  const id = email.email_id;
  const said = writes.said[id];
  const held = email.outcome === "held_back";
  const matters = email.needs_you === null ? null : (said ?? email.needs_you);
  const corrected = said !== undefined || email.corrected !== null;
  const who = whoOf(email);
  const subject = email.subject || "No subject";
  const came =
    held && said
      ? "I read it with your next mail"
      : outcomeWords(email, matters ?? false) +
        (corrected && matters !== null ? `. ${saidWord(matters)}` : "");
  return (
    <Line
      wrap
      main={<span className="wrap-anywhere">{who}</span>}
      note={
        <span className="wrap-anywhere">
          {subject} · <span className="num">{timeOrWhen(format, email.at)}</span> · {came}
          {email.capture_id && (
            <>
              {". "}
              <Link
                className="link"
                to="/added/$captureId"
                params={{ captureId: email.capture_id }}
                aria-label={`See what I found: ${who}, ${subject}`}
              >
                See what I found
              </Link>
            </>
          )}
        </span>
      }
      end={
        matters !== null ? (
          <Correct email={{ ...email, id }} matters={matters} writes={writes} />
        ) : (
          held &&
          !said && (
            <Button
              small
              action="show"
              aria-label={`Read it anyway: ${who}, ${subject}`}
              onClick={() => void writes.readAnyway(id)}
            >
              Read it anyway
            </Button>
          )
        )
      }
    />
  );
}

/** At the list's end: it reads on as it comes into view, and by a press. After one that failed, only by a press. */
function Older({ busy, failed, onMore }: { busy: boolean; failed: boolean; onMore: () => void }) {
  const end = useRef<HTMLDivElement>(null);
  const more = useRef(onMore);
  useEffect(() => {
    more.current = onMore;
  });
  useEffect(() => {
    if (!end.current || busy || failed || !("IntersectionObserver" in window)) return;
    const seen = new IntersectionObserver((entries) => {
      if (entries.some(({ isIntersecting }) => isIntersecting)) more.current();
    });
    seen.observe(end.current);
    return () => {
      seen.disconnect();
    };
  }, [busy, failed]);
  return (
    <div ref={end} className="grid justify-items-start gap-3">
      {failed && !busy && <Warning>I couldn&apos;t read the older ones. Try again.</Warning>}
      <Button small disabled={busy} onClick={onMore}>
        {busy ? "Reading older ones…" : "Show older ones"}
      </Button>
    </div>
  );
}

export function SortedMail() {
  const writes = useSortedWrites();
  const { data, error, hasNextPage, isFetchingNextPage, isFetchNextPageError, fetchNextPage } =
    useSorted();
  const emails = data?.pages.flat() ?? [];
  return (
    <section className="sec" aria-label="Your mail">
      <h2>Your mail</h2>
      <p className="muted">
        What I made of each email. Correct one, and I sort the next ones like it.
      </p>
      {error && !data && (
        <Warning>I couldn&apos;t read the list. Open this again in a while.</Warning>
      )}
      {data && !emails.length && <p className="muted">No email yet.</p>}
      <Lines>
        {emails.map((email) => (
          <Row key={email.email_id} email={email} writes={writes} />
        ))}
      </Lines>
      {hasNextPage && (
        <Older
          busy={isFetchingNextPage}
          failed={isFetchNextPageError}
          onMore={() => void fetchNextPage()}
        />
      )}
    </section>
  );
}
