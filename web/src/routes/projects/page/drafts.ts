// What you typed in an item's notes, kept on this device until it is saved or you let it go (features §3): a reload, a
// crash or a refused save never loses it. With it, the revision it started from, so a save names it.

const PREFIX = "jess-notes-";

export interface Draft {
  body: string;
  /** The revision the edit started from: null while the notes were never saved. */
  base: string | null;
  /** Refused: the notes changed since `base`. Both versions are shown until one is kept. */
  conflict?: boolean | undefined;
}

function isDraft(value: unknown): value is Draft {
  const draft = value as Partial<Draft> | null;
  return typeof draft?.body === "string" && (draft.base === null || typeof draft.base === "string");
}

export function readDraft(itemId: string): Draft | null {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(PREFIX + itemId) ?? "null");
    return isDraft(value) ? value : null;
  } catch {
    return null;
  }
}

export function keepDraft(itemId: string, draft: Draft) {
  try {
    localStorage.setItem(PREFIX + itemId, JSON.stringify(draft));
  } catch {
    // Storage refused (private mode, full): the draft lasts while the page is open
  }
}

export function forgetDraft(itemId: string) {
  try {
    localStorage.removeItem(PREFIX + itemId);
  } catch {
    // Nothing kept
  }
}
