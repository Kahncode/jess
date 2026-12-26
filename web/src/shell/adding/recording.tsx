// While you speak (daily-5-capture.js, Recording and Holding the mic): the pencil draws your voice, and how long it is.

import { useEffect, useState } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Listening } from "@/components/progress";
import type { MicProblem, Recorder } from "@/lib/recorder";
import { useAdding } from "@/shell/adding/context";
import { clock } from "@/shell/adding/words";

const TICK_MS = 250;

function Voice({ recorder }: { recorder: Recorder }) {
  const [length, setLength] = useState(recorder.length);
  useEffect(() => {
    const timer = setInterval(() => {
      setLength(recorder.length);
    }, TICK_MS);
    return () => {
      clearInterval(timer);
    };
  }, [recorder]);
  return (
    <div className="voice">
      <Listening level={recorder.level} label="Listening" />
      <span className="num">{clock(length)}</span>
    </div>
  );
}

export function RecordingView() {
  const { recorder, finish } = useAdding();
  return (
    <>
      <h3>{recorder ? "Listening" : "Opening the microphone"}</h3>
      {recorder ? (
        <Voice recorder={recorder} />
      ) : (
        <p className="muted">If your browser asks, allow it.</p>
      )}
      <div className="add-ends">
        <Button
          action="close"
          onClick={() => {
            finish("discard");
          }}
        >
          Discard
        </Button>
        <span className="grow" />
        {recorder && (
          <>
            <Button
              action="show"
              onClick={() => {
                finish("read");
              }}
            >
              Read first
            </Button>
            <Button
              action="send"
              variant="primary"
              autoFocus
              onClick={() => {
                finish("send");
              }}
            >
              Send
            </Button>
          </>
        )}
      </div>
    </>
  );
}

export function HoldingView() {
  const { recorder } = useAdding();
  return (
    <div className="held">
      <div className="held-up">
        <Icon name="lock" />
        <span className="small muted">Slide up to go hands-free</span>
      </div>
      {recorder && <Voice recorder={recorder} />}
      <div className="add-ends">
        <span className="small muted grow">
          <Icon name="left" /> Slide to cancel
        </span>
        <span className="held-mic">
          <Icon name="mic" />
        </span>
      </div>
      <p className="small muted">Let go to send.</p>
    </div>
  );
}

const installed = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(display-mode: standalone)").matches;

const PROBLEMS: Record<MicProblem, { title: string; text: string }> = {
  blocked: { title: "I'm not allowed to use the microphone", text: "" },
  none: {
    title: "I found no microphone",
    text: "Connect one, or allow your browser to use it in your device's settings, then try again.",
  },
  failed: {
    title: "The microphone didn't start",
    text: "Another app may be using it. Close that one, then try again.",
  },
};
// Every browser has it beside the address; an installed app has no address to click
const ALLOW_IN_BROWSER =
  "Click the icon at the left of the address, set Microphone to Allow, then try again.";
const ALLOW_INSTALLED =
  "Open your device's settings, then Apps, this app, Permissions. Allow Microphone, then try again.";

export function BlockedView({ problem }: { problem: MicProblem }) {
  const { show, record } = useAdding();
  const { title, text } = PROBLEMS[problem];
  return (
    <>
      <div role="alert">
        <h3>{title}</h3>
        <p className="muted">{text || (installed() ? ALLOW_INSTALLED : ALLOW_IN_BROWSER)}</p>
      </div>
      <div className="add-ends">
        <Button
          action="edit"
          onClick={() => {
            show({ name: "typing" });
          }}
        >
          Type it
        </Button>
        <span className="grow" />
        <Button
          action="run"
          autoFocus
          onClick={() => {
            record(null);
          }}
        >
          Try again
        </Button>
      </div>
    </>
  );
}
