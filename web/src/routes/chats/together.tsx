// A task you do together, in the chat its time opened (daily-3-talk.js, "A task together"): when it is, and what closes
// it or gives it another time. Jess opened the chat itself: nothing here calls a model.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { itemQuery } from "@/routes/projects/data";
import { FinishQuestion } from "@/routes/projects/page/finish-question";
import { KIND_WORD } from "@/routes/projects/page/more";
import { useFinish } from "@/routes/projects/use-finish";
import { whyRefused } from "@/routes/week/use-moving";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { useWrite } from "@/shell/undo-context";

type Together = Schemas["TogetherView"];

/** Its first other free time, as the Week offers them. */
function useAnotherTime({ block_id: block, starts_at, ends_at }: Together) {
  const format = useFormat();
  const write = useWrite();
  const [looking, setLooking] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const find = async () => {
    if (!block || !starts_at || !ends_at || looking) return;
    const params = { path: { block_id: block } };
    setLooking(true);
    setFailed(null);
    try {
      const place = dataOf(await api.GET("/api/blocks/{block_id}/place", { params }));
      const [to] = place.fits;
      if (!to) {
        setFailed("I found no other free time in the weeks planned.");
        return;
      }
      await write(
        (init) =>
          api.POST("/api/blocks/{block_id}/move", {
            params,
            body: { starts_at: to.starts_at, ends_at: to.ends_at },
            ...init,
          }),
        () => `Moved to ${format.when(to.starts_at)}`,
      );
    } catch (error) {
      setFailed(`I couldn't move it. ${whyRefused(error)}`);
    } finally {
      setLooking(false);
    }
  };
  return { find, looking, failed };
}

/** Under the task, while it is to do. */
export function TogetherButtons({ together }: { together: Together }) {
  const now = useNow();
  const { data: item } = useQuery(itemQuery(together.item_id));
  const finish = useFinish();
  const another = useAnotherTime(together);
  if (together.done) return <p className="muted">Done.</p>;
  // Past its time, it slipped: it is given a new one with the others
  const isToCome = together.ends_at !== null && Date.parse(together.ends_at) > now.getTime();
  return (
    <>
      <div className="flex flex-wrap gap-2">
        <Button
          action="confirm"
          disabled={!item}
          onClick={() => {
            if (item) void finish.finish(item);
          }}
        >
          It&apos;s done
        </Button>
        {isToCome && (
          <Button action="plan" disabled={another.looking} onClick={() => void another.find()}>
            Find another time
          </Button>
        )}
      </div>
      {finish.asking && item && (
        <FinishQuestion open={finish.asking.open} word={KIND_WORD[item.preset]} finish={finish} />
      )}
      {finish.failed && <Warning>{finish.failed}</Warning>}
      {another.failed && <Warning>{another.failed}</Warning>}
    </>
  );
}
