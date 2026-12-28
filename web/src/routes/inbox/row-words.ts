// What a card's row says in a list, in the Inbox and under Can wait in Today: its icon, and the line under its title.

import type { IconName } from "@/components/actions";
import type { Formatter } from "@/lib/format";
import { plainText } from "@/lib/markdown";
import { type Card, isCleanup, isKit, isUpdate, type Shown } from "@/routes/inbox/data";
import { mailGist, mailIcon } from "@/routes/inbox/mail-words";
import { modelGist } from "@/routes/inbox/model-words";
import { planGist } from "@/routes/inbox/plan-words";
import { gistOf, iconOf } from "@/routes/inbox/time-words";

/** What is wrong with an approval someone may be using to trick you (D133). */
function wrongOf({ payload }: Card): string | undefined {
  return payload.template === "approve" ? payload.large_warning?.wrong : undefined;
}

/** The line under a card's title in a list; empty when it has none. */
export function rowNote(card: Card, format: Formatter): string {
  return (
    wrongOf(card) ??
    mailGist(card) ??
    modelGist(card, format) ??
    gistOf(card, format) ??
    planGist(card, format) ??
    note(card)
  );
}

function note(card: Card): string {
  if (isKit(card)) return "Not saved yet";
  const payload = card.payload;
  if (payload.template === "approve") {
    const first = payload.facts[0];
    return first ? `${first.label} ${first.value}` : "";
  }
  return "line" in payload && payload.line ? plainText(payload.line) : "";
}

/** A card's icon in a list. */
export function rowIcon({ card, refusal }: Shown): IconName {
  if (wrongOf(card)) return "warn";
  if (isUpdate(card)) return "install";
  if (isKit(card)) return "key";
  if (isCleanup(card)) return "trash";
  const own = mailIcon(card) ?? iconOf(card);
  if (own && !refusal) return own;
  if (card.payload.template === "approve") return "lock";
  return refusal ? "warn" : "chat";
}
