import { Button } from "@/components/button";
import { useAssistant } from "@/lib/theme";

/** Stop, in three steps: pause a routine, stop the current work, freeze Jess. */
export function StopControls({
  onPause,
  onStop,
  onFreeze,
}: {
  onPause: () => void;
  onStop: () => void;
  onFreeze: () => void;
}) {
  const { name } = useAssistant();
  return (
    <div className="stop flex flex-wrap gap-2" role="group" aria-label="Stop">
      <Button action="pause" onClick={onPause}>
        Pause a routine
      </Button>
      <Button action="close" onClick={onStop}>
        Stop current work
      </Button>
      <Button action="freeze" variant="delete" onClick={onFreeze}>
        Freeze {name}
      </Button>
    </div>
  );
}
