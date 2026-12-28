import { ListenControl } from "@/components/listen";
import { Part } from "@/gallery/frame";

const ignore = () => undefined;
const LISTENING = {
  what: "this text",
  onListen: ignore,
  onPause: ignore,
  onResume: ignore,
  onStop: ignore,
};

/** Listen, in each of its states. */
export function Listens() {
  return (
    <Part name="Listen: to press, waiting for the voice, reading, paused, and why it can't">
      <div className="grid gap-4">
        <ListenControl {...LISTENING} state="idle" />
        <ListenControl {...LISTENING} state="starting" />
        <ListenControl {...LISTENING} state="playing" />
        <ListenControl {...LISTENING} state="paused" />
        <ListenControl
          {...LISTENING}
          state="idle"
          failed="I couldn't read this aloud. Try again."
        />
      </div>
    </Part>
  );
}
