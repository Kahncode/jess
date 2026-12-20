import { useEffect, useId, useRef } from "react";

import { Button } from "@/components/button";

export interface ConfirmProps {
  open: boolean;
  /** The question, a sentence: "Remove the work calendar?" */
  title: string;
  /** What it does and what it leaves. */
  text: string;
  /** The final action's label, a verb: "Remove". */
  confirm: string;
  /** Keeping it, a verb: "Keep it". */
  keep: string;
  onConfirm: () => void;
  onClose: () => void;
}

/**
 * The confirmation of something that can't be undone: the browser's own dialog, and the one place for a filled brick
 * button. Escape or Keep closes it.
 */
export function ConfirmDialog({
  open,
  title,
  text,
  confirm,
  keep,
  onConfirm,
  onClose,
}: ConfirmProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    } else if (!open && dialog.open) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [open]);
  return (
    <dialog ref={ref} className="card modal confirm" aria-labelledby={heading} onClose={onClose}>
      <h2 id={heading}>{title}</h2>
      <p>{text}</p>
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" onClick={onClose} autoFocus>
          {keep}
        </Button>
        <Button action="delete" variant="final" onClick={onConfirm}>
          {confirm}
        </Button>
      </div>
    </dialog>
  );
}
