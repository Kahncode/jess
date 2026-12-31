// Beside a chat you bring things over in (daily-4-chats.js, Bringing things over): its parts and where each is, live, the
// first card that waits, Pause or Go on, and deleting the files now. On a phone, the other side of the chat.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Dot, Line, Lines } from "@/components/surfaces";
import { useInbox } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { useSay } from "@/shell/undo-context";
import { type Import, importPartsQuery, isToCome } from "./data";
import { deleteDump, useGoing } from "./use-going";
import { whereIs } from "./words";

const FEW = 6;

function PartLines({ importId }: { importId: string }) {
  const { data: parts = [] } = useQuery(importPartsQuery(importId));
  const [all, setAll] = useState(false);
  const next = parts.find((part) => isToCome(part) && part.state !== "preparing")?.id;
  const shown = all || parts.length <= FEW + 1 ? parts : parts.slice(0, FEW);
  return (
    <>
      <Lines>
        {shown.map((part) => {
          const { word, dot, why } = whereIs(part, part.id === next);
          return (
            <Line
              key={part.id}
              main={part.title}
              note={why}
              end={
                <span className="small flex items-center gap-2">
                  <Dot status={dot} />
                  {word}
                </span>
              }
            />
          );
        })}
      </Lines>
      {shown.length < parts.length && (
        <p className="small">
          <LinkButton
            onClick={() => {
              setAll(true);
            }}
          >
            Show the {parts.length - shown.length} others
          </LinkButton>
        </p>
      )}
    </>
  );
}

/** Its heading: how many parts, once they are known. */
function useHeading(it: Import): string {
  const { data: parts = [] } = useQuery(importPartsQuery(it.id));
  if (!parts.length) return `From ${it.source}`;
  return parts.length === 1 ? "1 part" : `${String(parts.length)} parts`;
}

function Files({ it }: { it: Import }) {
  const client = useQueryClient();
  const say = useSay();
  const [asking, setAsking] = useState(false);
  if (it.dump !== "there")
    return <p className="small muted">{it.why ?? "The file is deleted. What you kept stays."}</p>;
  const close = () => {
    setAsking(false);
  };
  const remove = () => {
    close();
    deleteDump(it.id)
      .then(() => {
        say("File deleted");
      })
      .catch(() => {
        say("I couldn't delete the file. Try again.");
      })
      .finally(() => {
        void client.invalidateQueries({ queryKey: ["imports"] });
      });
  };
  return (
    <>
      <p className="small muted">
        I delete the file 30 days after your last answer.{" "}
        <LinkButton
          onClick={() => {
            setAsking(true);
          }}
        >
          Delete it now
        </LinkButton>
      </p>
      <ConfirmDialog
        open={asking}
        title="Delete the file now?"
        text="It goes for good, and I can't prepare the parts that are left. What you kept stays, and so do the cards in your Inbox."
        confirm="Delete it"
        keep="Keep it"
        onConfirm={remove}
        onClose={close}
      />
    </>
  );
}

function Moves({ it }: { it: Import }) {
  const router = useRouter();
  const go = useGoing(it.id);
  const { cards } = useInbox();
  const first = cards.find(
    ({ card, closed }) => !closed && besideOf(card, "import_part")?.import_id === it.id,
  )?.card.id;
  const atWork = it.going === "grouping" || it.going === "parts";
  if (!first && !atWork && it.going !== "paused") return null;
  return (
    <div className="flex flex-wrap gap-2">
      {first && (
        <Button
          action="show"
          onClick={() => void router.navigate({ to: "/inbox", search: { open: first } })}
        >
          Open the first
        </Button>
      )}
      {atWork && (
        <Button action="pause" onClick={() => void go("pause")}>
          Pause
        </Button>
      )}
      {it.going === "paused" && (
        <Button action="run" onClick={() => void go("go_on")}>
          Go on
        </Button>
      )}
    </div>
  );
}

/** Why it doesn't move; nothing while it does. */
function stuckWords({ going, stuck_why: why }: Import): string | null {
  if (going === "paused") return why ? `Paused: ${why}` : "Paused. Nothing new starts.";
  return why ? `${why}. I try again by myself.` : null;
}

function OneImport({ it }: { it: Import }) {
  const heading = useHeading(it);
  const stuck = stuckWords(it);
  return (
    <>
      <section className="sec" aria-label={`From ${it.source}`}>
        <h3>{heading}</h3>
        {it.going === "grouping" && <p className="muted">I&apos;m looking at what is there.</p>}
        {stuck && <p className="muted">{stuck}</p>}
        <PartLines importId={it.id} />
      </section>
      <Moves it={it} />
      <Files it={it} />
    </>
  );
}

export function PartsPanel({ imports }: { imports: readonly Import[] }) {
  return imports.map((it) => <OneImport key={it.id} it={it} />);
}
