// What an appointment pushed aside (features §7; plan-week.js, Conflict): one line for all that moved together, with
// Undo. An appointment's title may be anyone's words: it is text, never markup.

import { Fragment, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { useFormat } from "@/shell/format";
import { useUndo } from "@/shell/undo-context";
import type { Displaced } from "./data";
import { quoted, spokenWhen } from "./words";

function between(at: number, count: number): string {
  if (at === 0) return "";
  return at === count - 1 ? " and " : ", ";
}

function One({ displaced, onOpen }: { displaced: Displaced; onOpen: (id: string) => void }) {
  const format = useFormat();
  const undo = useUndo();
  const [busy, setBusy] = useState(false);
  const { by, blocks } = displaced;
  return (
    <div className="p-notice" role="status">
      <p>
        {by.length ? quoted(by) : "Something"} came up, so I moved{" "}
        {blocks.map((block, at) => (
          <Fragment key={block.block_id}>
            {between(at, blocks.length)}
            <LinkButton
              onClick={() => {
                onOpen(block.block_id);
              }}
            >
              {block.title}
            </LinkButton>{" "}
            from {spokenWhen(format, block.was.starts_at)} to{" "}
            {spokenWhen(format, block.now.starts_at)}
          </Fragment>
        ))}
        .
      </p>
      <span className="row">
        <Button
          small
          action="undo"
          disabled={busy}
          onClick={() => {
            setBusy(true);
            void undo(displaced.change_set_id).finally(() => {
              setBusy(false);
            });
          }}
        >
          Undo
        </Button>
      </span>
    </div>
  );
}

export interface DisplacedNoticeProps {
  displaced: readonly Displaced[];
  /** Opens a block in the week, by its id. */
  onOpen: (blockId: string) => void;
}

export function DisplacedNotice({ displaced, onOpen }: DisplacedNoticeProps) {
  return displaced.map((each) => <One key={each.change_set_id} displaced={each} onOpen={onOpen} />);
}
