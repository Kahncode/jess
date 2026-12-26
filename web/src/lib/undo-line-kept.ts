// The undo line, kept in the tab for as long as it shows, so a reload still offers Undo: what leaves Jess goes ten
// seconds after your yes, whether or not the app was reloaded meanwhile (features §9b).

const KEY = "jess-undo-line";

export interface KeptLine {
  text: string;
  after?: string | undefined;
  changeSetId: string;
  /** When the line goes, in ms since the epoch. */
  until: number;
  /** What it says waits until then. */
  held: boolean;
}

export function keepLine(line: KeptLine | null) {
  try {
    if (line) sessionStorage.setItem(KEY, JSON.stringify(line));
    else sessionStorage.removeItem(KEY);
  } catch {
    // A tab that keeps nothing: a reload then loses the line, and Activity still has the change
  }
}

/** The line shown before the reload, while its time isn't over. */
export function keptLine(): KeptLine | null {
  try {
    const line = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as KeptLine | null;
    return line && line.until > Date.now() ? line : null;
  } catch {
    return null;
  }
}
