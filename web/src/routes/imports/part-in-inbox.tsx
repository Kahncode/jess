// The Inbox's card of a part of what you bring over (features §4b, daily-1-parts.js), and what is beside it: where it
// comes from, how it was read, and how many parts are left.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";

import { PartCard } from "@/components/part-card";
import { useAnswer } from "@/components/use-answer";
import { type Answer, type Answering, useCardKeys } from "@/routes/inbox/answering";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf, type BesideOf } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";
import {
  importPartQuery,
  importPartsQuery,
  importQuery,
  isToCome,
  type PartDetail,
  waitsForYou,
} from "./data";
import { PartQuestions } from "./part-questions";
import { useSkipping } from "./use-part";
import { partFacts, partGroups, partQuestion, whatIsLeft } from "./words";

type Beside = BesideOf<"import_part">;

interface Given {
  answer: Answer;
  label: string;
  pressed: "keep" | "skip";
}

function Things({ part, ...on }: { part: PartDetail } & Answering) {
  const format = useFormat();
  const keys = useCardKeys().question;
  const { out, toggle, onceSaved } = useSkipping(part, part.id);
  // One taken back stays where it is, under what is left out
  const [left] = useState(
    () => new Set(part.things.filter(({ outcome }) => outcome === "left_out").map(({ id }) => id)),
  );
  const { groups, leftOut } = partGroups(format, part.things, left);
  const { card, answer, beat, press } = useAnswer<Given>((given) => {
    on.onAnswer(given.answer, given.label);
  }, on.onDone);
  const kept = part.things.length - out.size;
  // A key pressed fast through the questions must never add the part
  const own = part.questions.length ? [] : keys;
  return (
    <>
      <PartQuestions part={part} keys={keys} />
      <PartCard
        card={card}
        {...partQuestion(part.kind, kept)}
        groups={groups}
        leftOut={leftOut}
        out={out}
        keep={`Add ${String(kept)}`}
        shortcuts={own}
        chosen={beat ? answer?.pressed : null}
        onToggle={toggle}
        onKeep={() => {
          const skipped = part.things.filter(
            ({ id, outcome }) => out.has(id) && outcome !== "left_out",
          );
          onceSaved(() => {
            press({
              answer: {
                template: "confirm",
                confirmed: true,
                left_out: skipped.map(({ id }) => id),
              },
              label: `Add ${String(kept)}`,
              pressed: "keep",
            });
          });
        }}
        onSkip={() => {
          press({
            answer: { template: "confirm", confirmed: false },
            label: "Skip this part",
            pressed: "skip",
          });
        }}
      />
    </>
  );
}

/** `otherwise`: the plain question, while what is in the part can't be read, as offline. */
export function PartToKeep({
  beside,
  otherwise,
  ...on
}: { beside: Beside; otherwise: ReactNode } & Answering) {
  const { data, isFetching } = useQuery(importPartQuery(beside.part_id));
  if (data) return <Things part={data} {...on} />;
  return isFetching ? null : otherwise;
}

function Left({ beside }: { beside: Beside }) {
  const { data: from } = useQuery(importQuery(beside.import_id));
  const { data: parts } = useQuery(importPartsQuery(beside.import_id));
  if (!parts) return null;
  return (
    <p className="small muted">
      {whatIsLeft(parts.filter(waitsForYou).length, parts.filter(isToCome).length)}{" "}
      {from?.chat_id && (
        <Link className="link" to="/chats" search={{ open: from.chat_id }}>
          Open the chat
        </Link>
      )}
    </p>
  );
}

function AboutPart({ beside }: { beside: Beside }) {
  const { data } = useQuery(importPartQuery(beside.part_id));
  return (
    <aside className="inbox-aside">
      {data && (
        <Part title="This part">
          <Facts rows={partFacts(data, beside.source)} />
        </Part>
      )}
      <Left beside={beside} />
    </aside>
  );
}

/** Beside the card of something new, when it is bringing things over (daily-1-items.js, Something new). */
function AboutBringing() {
  return (
    <aside className="inbox-aside">
      <Part title="What happens">
        <Facts
          rows={[
            ["You need", "A file with what you have there. I tell you how"],
            ["If you skip", "Ask me in a chat, any day"],
          ]}
        />
      </Part>
    </aside>
  );
}

/** Beside the card open, when it is about what you bring from elsewhere. */
export function ImportAside({ card }: { card: Card }) {
  const beside = besideOf(card, "import_part");
  if (beside) return <AboutPart beside={beside} />;
  return card.matter_key === "onboarding:feature:import" ? <AboutBringing /> : null;
}
