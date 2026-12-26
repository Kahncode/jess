import { Button } from "@/components/button";

export interface UndoLineProps {
  text: string;
  /** What leaves Jess goes in this many seconds, counted down. */
  seconds?: number | undefined;
  /** A sentence after it. */
  after?: string | undefined;
  onUndo?: (() => void) | undefined;
}

/** What just happened, with Undo: "Sending to Marta in 10 s". One at a time, at the bottom. */
export function UndoLine({ text, seconds, after, onUndo }: UndoLineProps) {
  return (
    <div className="undo-line" role="status">
      <span className="min-w-0 flex-1">
        {text}
        {seconds !== undefined && (
          <>
            {/* Read out once, not at each second */}
            <span className="sr-only"> in a few seconds</span>
            <span className="num" aria-hidden="true">{` in ${String(seconds)} s`}</span>
          </>
        )}
        {after && `. ${after}`}
      </span>
      {onUndo && (
        <Button action="undo" small onClick={onUndo}>
          Undo
        </Button>
      )}
    </div>
  );
}
