import { Button } from "@/components/button";

/** What just happened, with Undo: "Sending to Marta in 10 s". One at a time, at the bottom. */
export function UndoLine({ text, onUndo }: { text: string; onUndo?: (() => void) | undefined }) {
  return (
    <div className="undo-line" role="status">
      <span className="min-w-0 flex-1">{text}</span>
      {onUndo && (
        <Button action="undo" small onClick={onUndo}>
          Undo
        </Button>
      )}
    </div>
  );
}
