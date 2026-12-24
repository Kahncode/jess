import { Button } from "@/components/button";
import type { ButtonAnswer } from "@/components/decision";

/** Answers as buttons: during the beat, the pressed one is marked by its fill and the others step back. */
export function AnswerButtons({
  answers,
  answer,
  beat,
  onPress,
}: {
  answers: ButtonAnswer[];
  answer: string | null;
  beat: boolean;
  onPress: (id: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2" data-answering={beat ? "" : undefined}>
      {answers.map((button) => (
        <Button
          key={button.id}
          action={button.action}
          variant={button.primary ? "primary" : undefined}
          data-chosen={beat && answer === button.id ? "" : undefined}
          onClick={() => {
            if (button.onOpen) button.onOpen();
            else onPress(button.id);
          }}
        >
          {button.label}
          {button.shortcut && <kbd>{button.shortcut}</kbd>}
        </Button>
      ))}
    </div>
  );
}
