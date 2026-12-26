// The words of what you added (voice.md): why it waits, and what came of it.

import type { KeptCapture } from "@/lib/captures-kept";
import type { Why } from "@/lib/captures-send";
import type { Formatter } from "@/lib/format";
import type { Item } from "@/routes/projects/data";
import { dueDay, length } from "@/routes/projects/words";
import type { Review } from "@/shell/adding/queries";

/** Why nothing goes now, over the list. */
export const WAITS: Record<Why, string> = {
  offline: "No network. I send these when it's back.",
  unreachable: "I can't be reached. These go by themselves when I'm back.",
  updating: "I'm updating. These go by themselves when I'm back.",
  "signed-out": "Sign in again, and these go by themselves.",
};

/** Why a recording is still on the device. */
export const RECORDING_WAITS: Record<Why, string> = {
  offline: "Saved on this device. No network, and it goes by itself when it's back.",
  unreachable: "Saved on this device. I can't be reached, and it goes by itself when I'm back.",
  updating: "Saved on this device. I'm updating, and it goes by itself when I'm back.",
  "signed-out": "Saved on this device. Sign in again, and it goes by itself.",
};

const REFUSED: Record<string, string> = {
  too_large: "Too large for me to take.",
  wrong_type: "I can't read this kind of file.",
};
export const refusedWords = ({ refused }: KeptCapture) =>
  refused === undefined ? null : (REFUSED[refused] ?? "I couldn't take this as it is.");

/** "3 min 12", "42 s". */
export function lasts(ms: number): string {
  const seconds = Math.max(1, Math.round(ms / 1000));
  const rest = String(seconds % 60).padStart(2, "0");
  return seconds < 60 ? `${String(seconds)} s` : `${String(Math.floor(seconds / 60))} min ${rest}`;
}

/** The clock of a recording: "0:14". */
export function clock(ms: number): string {
  const seconds = Math.floor(ms / 1000);
  return `${String(Math.floor(seconds / 60))}:${String(seconds % 60).padStart(2, "0")}`;
}

export interface Around {
  format: Formatter;
  items: readonly Item[];
  spaces: readonly { id: string; name: string }[];
  /** When it is planned, if it is this week. */
  plannedAt: (itemId: string) => string | undefined;
}

type Found = NonNullable<Review["things"][number]["item"]>;

/** "Home repairs · 5 min · Thu 17/12, 17:10". */
function details(item: Found, { format, items, spaces, plannedAt }: Around): string {
  const project = items.find(({ id }) => id === item.parent_id)?.title;
  const at = plannedAt(item.id);
  const due = item.due ? `due ${dueDay(format, item.due)}` : null;
  return [
    project ?? spaces.find(({ id }) => id === item.space_id)?.name,
    item.estimate_min ? length(item.estimate_min) : null,
    at ? format.when(at) : due,
  ]
    .filter(Boolean)
    .join(" · ");
}

const count = (many: number, one: string) => `${String(many)} ${one}${many === 1 ? "" : "s"}`;

export interface Became {
  words: string;
  /** Its page, to change it. */
  itemId?: string;
  /** It waits for you in the Inbox: on this card, when it is one. */
  inbox?: { card?: string };
}

/** What a sorted capture became. */
export function became({ things }: Review, around: Around): Became {
  const cards = things.flatMap(({ questions }) => questions.map(({ id }) => id));
  const proposed = things.filter(({ outcome }) => outcome === "proposed").length;
  const [only] = things;
  if (proposed)
    return { words: `${count(proposed, "thing")} to look at. Nothing is added yet`, inbox: {} };
  if (!only || things.every(({ outcome }) => outcome === "nothing" || outcome === "skipped"))
    return { words: "Nothing to add in it" };
  if (things.length === 1) {
    if (cards[0]) return { words: "I have a question about it", inbox: { card: cards[0] } };
    if (!only.item) return { words: "Added" };
    const itemId = only.item.id;
    if (only.outcome === "matched") return { words: `Already there: ${only.item.title}`, itemId };
    if (only.outcome === "unsorted") return { words: "Kept as you said it", itemId };
    return { words: details(only.item, around) || "Added", itemId };
  }
  const settled = things.length - things.filter(({ questions }) => questions.length > 0).length;
  if (!cards.length) return { words: `${count(settled, "thing")} added` };
  const asked = `${count(cards.length, "question")} in your Inbox`;
  return {
    words: `${String(settled)} added, ${asked}`,
    inbox: { ...(cards[0] && { card: cards[0] }) },
  };
}
