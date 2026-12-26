// The two ways in, beside each other: the mic, tapped or held (D110), and the +, with how many wait on it.

import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Count } from "@/components/surfaces";
import { type SaidIn, useAdding } from "@/shell/adding/context";
import { capturesQuery } from "@/shell/adding/queries";
import { useShortcut, useShortcutKey } from "@/shell/shortcut-registry";

export interface MicProps {
  /** Where its text goes: a chat, asked when it starts. Left out: it is added. */
  chat?: (() => SaidIn) | undefined;
  /** In a field's end, rather than a button beside it. */
  inField?: boolean | undefined;
}

/** Record: a tap or its key starts, holding it with a finger is as in WhatsApp. */
export function MicButton({ chat, inField }: MicProps) {
  const { record, hold } = useAdding();
  return (
    <button
      type="button"
      className={inField ? "mic" : "mic btn square"}
      aria-label="Record"
      title="Record"
      onClick={() => {
        record(chat?.() ?? null);
      }}
      onPointerDown={(event) => {
        if (event.pointerType !== "touch" || !event.isPrimary) return;
        // The page keeps the finger, as the button goes when the panel changes
        try {
          document.documentElement.setPointerCapture(event.pointerId);
        } catch {
          // The finger lifted already
        }
        hold(event, chat?.() ?? null);
      }}
      onContextMenu={(event) => {
        // A long press would open the browser's menu
        event.preventDefault();
      }}
    >
      <Icon name="mic" />
    </button>
  );
}

/** How many wait for the network, for Jess, or for you to read them. */
function useWaiting(): number {
  const { kept } = useAdding();
  const { data: unsorted = [] } = useQuery(capturesQuery);
  const here = new Set(kept.map(({ id }) => id));
  const there = unsorted.filter(
    ({ id, state }) => (state === "to_read" || state === "failed") && !here.has(id),
  );
  return kept.length + there.length;
}

/** The +, on every screen beside the field Jess reads. */
export function AddButton() {
  const { view, show, recorder } = useAdding();
  const key = useShortcutKey("add");
  const waiting = useWaiting();
  const open = () => {
    show(recorder ? { name: "recording" } : { name: "typing" });
  };
  useShortcut("add", open);
  return (
    <span className="add-button">
      <Button
        action="add"
        square
        aria-label="Add something"
        aria-haspopup="dialog"
        aria-expanded={view !== null}
        title={key ? `Add something (${key})` : "Add something"}
        onClick={() => {
          if (view && !recorder) show(null);
          else open();
        }}
      />
      {waiting > 0 && <Count value={waiting} label="waiting to go" />}
    </span>
  );
}
