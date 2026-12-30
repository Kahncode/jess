// One of several to choose from, colored in once chosen.

import { colorIn, uncolor } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

export function Option({
  name,
  note,
  chosen,
  onChoose,
}: {
  name: string;
  note?: string | undefined;
  chosen: boolean;
  onChoose: () => void;
}) {
  const { ref } = useDrawn<HTMLButtonElement, boolean>(chosen, (marks, option, was) => {
    if (chosen) colorIn(marks, option);
    else if (was) uncolor(marks, option);
  });
  return (
    <button ref={ref} type="button" className="opt" aria-pressed={chosen} onClick={onChoose}>
      <i />
      <span>
        {name}
        {note && (
          <>
            <br />
            <span className="small muted">{note}</span>
          </>
        )}
      </span>
    </button>
  );
}
