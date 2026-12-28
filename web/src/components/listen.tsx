import { useRef } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";

export interface ListenProps {
  /** What it reads, for a screen reader: "this reply". */
  what: string;
  state: "idle" | "starting" | "playing" | "paused";
  /** Why it could not be read, in words. */
  failed?: string | undefined;
  onListen: () => void;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
}

/** Listen: reads a text aloud, then pauses, goes on or stops. */
export function ListenControl(props: ListenProps) {
  const { what, state, failed, onListen, onPause, onResume, onStop } = props;
  const main = useRef<HTMLButtonElement>(null);
  const [label, action, onPress] = (
    {
      idle: ["Listen", "listen", onListen],
      starting: ["Pause", "pause", onPause],
      playing: ["Pause", "pause", onPause],
      paused: ["Resume", "run", onResume],
    } as const
  )[state];
  return (
    <div className="listen">
      {/* One button all along, so the keyboard stays on it */}
      <Button
        ref={main}
        small
        action={action}
        aria-label={state === "idle" ? `Listen to ${what}` : `${label} reading ${what}`}
        onClick={onPress}
      >
        {label}
      </Button>
      {state !== "idle" && (
        <Button
          small
          action="close"
          aria-label={`Stop reading ${what}`}
          onClick={() => {
            main.current?.focus();
            onStop();
          }}
        >
          Stop
        </Button>
      )}
      <span className="small muted" role="status">
        {state === "starting" && "One moment"}
      </span>
      {failed && (
        <p className="small listen-failed" role="alert">
          <Icon name="warn" />
          {failed}
        </p>
      )}
    </div>
  );
}
