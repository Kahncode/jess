// Settings, How to work with me (setup-notices.js; features §1, §16b): the soul file, how you want Jess to talk, with
// how full it is. A save names the version it started from; when another was saved since, you keep one. The rest of the
// page, working together, comes with the working agreement.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Card, Meter, Warning } from "@/components/surfaces";
import { refusalText } from "@/routes/settings/data";
import { Section } from "@/routes/settings/section";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

type Soul = Schemas["SoulView"];
type Saved = Pick<Soul, "body" | "revision_id">;

const TITLE = "Voice and character";

const soulQuery = liveQuery({
  queryKey: ["soul"],
  queryFn: async () => dataOf(await api.GET("/api/agreement/soul")),
  tables: ["agreement_docs"],
});

/** What is typed, from the version it started from; null while nothing differs from what Jess holds. */
interface Draft {
  body: string;
  base: string | null;
}

function useSoul(soul: Soul) {
  const write = useWrite();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [since, setSince] = useState<Saved | null>(null);
  const [refused, setRefused] = useState("");
  const send = async ({ body, base }: Draft) => {
    setRefused("");
    try {
      const written = await write((init) =>
        api.PUT("/api/agreement/soul", { body: { body, base_revision_id: base }, ...init }),
      );
      queryClient.setQueryData(soulQuery.queryKey, written.value);
      setDraft(null);
      setSince(null);
    } catch (error) {
      if (error instanceof ApiError && error.code === "body_changed")
        setSince((error.body as { current: Saved }).current);
      else setRefused(refusalText(error, { too_long: "It is too long, so nothing was saved." }));
    }
  };
  return {
    body: draft?.body ?? soul.body,
    changed: draft !== null && draft.body !== soul.body,
    since,
    refused,
    type: (body: string) => {
      setDraft({ body, base: draft?.base ?? soul.revision_id ?? null });
    },
    save: () => (draft ? send(draft) : Promise.resolve()),
    keepMine: () =>
      draft && since
        ? send({ body: draft.body, base: since.revision_id ?? null })
        : Promise.resolve(),
    keepSaved: async () => {
      setDraft(null);
      setSince(null);
      await queryClient.invalidateQueries({ queryKey: soulQuery.queryKey });
    },
  };
}

function SavedSince({
  body,
  onKeepMine,
  onKeepSaved,
}: {
  body: string;
  onKeepMine: () => void;
  onKeepSaved: () => void;
}) {
  return (
    <Card label="Saved since">
      <div>
        <h3>This changed while you were writing. Which do you keep?</h3>
        <p className="small muted">Yours is above, not saved yet. This one was saved since:</p>
      </div>
      <p className="whitespace-pre-line">{body || "Nothing: it was emptied."}</p>
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" onClick={onKeepMine}>
          Keep mine
        </Button>
        <Button action="undo" onClick={onKeepSaved}>
          Keep the saved one
        </Button>
      </div>
    </Card>
  );
}

function Editor({ soul }: { soul: Soul }) {
  const { body, changed, since, refused, type, save, keepMine, keepSaved } = useSoul(soul);
  // As the API counts them: characters, not the halves some are kept in
  const length = Array.from(body).length;
  const over = length - soul.cap;
  const share = length / soul.cap;
  const full = `${String(Math.round(share * 100))}% full`;
  return (
    <form
      className="sec"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <textarea
        className="write"
        aria-label={TITLE}
        rows={6}
        value={body}
        onChange={(event) => {
          type(event.target.value);
        }}
      />
      <Meter
        label={over > 0 ? "Too long" : "I read all of it in every conversation"}
        value={full}
        share={share}
        reached={over > 0}
        note={
          over > 0
            ? `Take out ${String(over)} ${over === 1 ? "character" : "characters"} to save it.`
            : undefined
        }
      />
      {refused && <Warning>{refused}</Warning>}
      {since ? (
        <SavedSince
          body={since.body}
          onKeepMine={() => void keepMine()}
          onKeepSaved={() => void keepSaved()}
        />
      ) : (
        <div>
          <Button type="submit" action="confirm" disabled={!changed || over > 0}>
            Save
          </Button>
        </div>
      )}
    </form>
  );
}

export function HowToWork() {
  const { data: soul } = useQuery(soulQuery);
  if (!soul) return null;
  return (
    <div className="page max-w-[720px]">
      <Section title={TITLE} about="Optional. Leave it empty and I stay plain.">
        <Editor soul={soul} />
      </Section>
    </div>
  );
}
