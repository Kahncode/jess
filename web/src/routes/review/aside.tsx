// Beside the weekly review's card in the Inbox: what is in it (daily-1-items.js).

import { useQuery } from "@tanstack/react-query";

import { Line, Lines } from "@/components/surfaces";
import { Part } from "@/routes/inbox/beside";
import { type Card, isWeeklyReview } from "@/routes/inbox/data";
import { reviewQuery } from "./data";
import { isShown, subOf } from "./words";

export function ReviewAside({ card }: { card: Card }) {
  const is = isWeeklyReview(card);
  const { data: review } = useQuery({ ...reviewQuery, enabled: is });
  if (!is || review?.state !== "open") return null;
  return (
    <aside className="inbox-aside">
      <Part title="What is in it">
        <Lines>
          {review.parts
            .filter((part) => isShown(review, part))
            .map((part) => (
              <Line
                key={part.id}
                main={part.name}
                end={<span className="small muted">{subOf(review, part)}</span>}
              />
            ))}
        </Lines>
      </Part>
    </aside>
  );
}
