// Leaving with something typed and not saved asks first: going to another page, opening something else on the same one,
// closing the app, or pressing Leave it.

import { useBlocker } from "@tanstack/react-router";
import { useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";

interface Asked {
  open: boolean;
  onLeave: () => void;
  onStay: () => void;
}

function Ask({ open, onLeave, onStay }: Asked) {
  return (
    <ConfirmDialog
      open={open}
      title="Leave without saving?"
      text="What you typed on this page isn't saved, and would be lost."
      confirm="Leave it unsaved"
      keep="Stay here"
      onConfirm={onLeave}
      onClose={onStay}
    />
  );
}

/** What is open on a screen, such as `/automations?open=…`: another one is another page. */
const openIn = (search: unknown) => (search as { open?: unknown }).open;

export function AskBeforeLeaving({ unsaved }: { unsaved: boolean }) {
  const { status, proceed, reset } = useBlocker({
    shouldBlockFn: ({ current, next }) =>
      unsaved &&
      (current.pathname !== next.pathname || openIn(current.search) !== openIn(next.search)),
    enableBeforeUnload: () => unsaved,
    withResolver: true,
  });
  return <Ask open={status === "blocked"} onLeave={() => proceed?.()} onStay={() => reset?.()} />;
}

/** Leave it, which closes what is being written. */
export function LeaveIt({ unsaved, onLeave }: { unsaved: boolean; onLeave: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <>
      <Button
        action="close"
        onClick={() => {
          if (unsaved) setAsking(true);
          else onLeave();
        }}
      >
        Leave it
      </Button>
      <Ask
        open={asking}
        onLeave={() => {
          setAsking(false);
          onLeave();
        }}
        onStay={() => {
          setAsking(false);
        }}
      />
    </>
  );
}
