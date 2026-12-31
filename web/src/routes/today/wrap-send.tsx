// The messages only you can send, in the evening wrap (features §13): each opens where you send it, with its text, and
// then leaves the list. One left out of it since, or answered in the Inbox, isn't there.

import { useQuery } from "@tanstack/react-query";

import { api, dataOf } from "@/api/client";
import { Button } from "@/components/button";
import type { Shown } from "@/routes/inbox/data";
import { isHandOff, openPage, pageAt } from "@/routes/inbox/mail-data";
import { besideOf } from "@/routes/inbox/time-words";
import type { PartRow } from "@/routes/routines/runs";
import { liveQuery } from "@/shell/live";
import { useSay, useWrite } from "@/shell/undo-context";
import { LinkRow, Section } from "./parts";

const sendListQuery = liveQuery({
  queryKey: ["send-list"],
  queryFn: async () => dataOf(await api.GET("/api/send-list")),
  tables: ["decisions", "change_sets"],
});

function useOpen() {
  const write = useWrite();
  const say = useSay();
  return (id: string, page: string) => {
    // At once: a page opened later than the press is held back by the browser
    openPage(page);
    write((init) =>
      api.POST("/api/send-list/{decision_id}/leave", {
        params: { path: { decision_id: id } },
        body: { how: "opened" },
        ...init,
      }),
    ).catch(() => {
      say("I couldn't note that you opened it. It is still in your Inbox.");
    });
  };
}

function Message({ row, id, shown }: { row: PartRow; id: string; shown: Shown | undefined }) {
  const open = useOpen();
  const message = shown && besideOf(shown.card, "message")?.message;
  const page = pageAt(message?.link);
  const app = shown && isHandOff(shown.card) ? "WhatsApp" : "Gmail";
  return (
    <LinkRow
      title={row.text}
      note={message?.text.trim().split("\n")[0] ?? row.note ?? undefined}
      href={page ? undefined : `/inbox?open=${encodeURIComponent(id)}`}
      end={
        page && (
          <Button
            small
            action="open-elsewhere"
            aria-label={`Open in ${app}: ${row.text}`}
            onClick={() => {
              open(id, page);
            }}
          >
            Open in {app}
          </Button>
        )
      }
    />
  );
}

export function SendList({
  rows,
  cards,
  readOnly,
}: {
  rows: readonly PartRow[];
  cards: readonly Shown[];
  readOnly: boolean;
}) {
  const { data } = useQuery({ ...sendListQuery, enabled: rows.length > 0 });
  const left = new Set(data?.messages.map(({ link }) => link?.id));
  const shown = rows.flatMap((row) =>
    row.link && left.has(row.link.id) ? [{ row, id: row.link.id }] : [],
  );
  if (readOnly || !shown.length) return null;
  return (
    <Section title="Messages for you to send">
      {shown.map(({ row, id }) => (
        <Message key={id} row={row} id={id} shown={cards.find(({ card }) => card.id === id)} />
      ))}
    </Section>
  );
}
