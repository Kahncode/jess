// The rest of what you decide of a skill or a script: pinned, locked, for one space, an earlier version.

import { useQuery } from "@tanstack/react-query";

import { Icon } from "@/components/icon";
import { type Entry, MenuButton } from "@/routes/projects/menu";
import { spacesQuery } from "@/shell/queries";
import type { Learned, ScriptPage, SkillPage } from "./data";
import type { OneWrite } from "./use-sending";
import { useLearnedWrites } from "./writes";

export function More({
  kind,
  page: { name, pinned, locked, space_id: spaceId, versions, edit },
  sending: { busy, run },
  onHistory,
}: {
  kind: Learned;
  page: SkillPage | ScriptPage;
  sending: OneWrite;
  onHistory: () => void;
}) {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const { decide } = useLearnedWrites(kind, name);
  const choose = (write: () => Promise<unknown>) => () => {
    if (!busy) void run(write);
  };
  const entries: Entry[] = [
    {
      key: "pin",
      label: pinned ? "Unpin" : "Pin",
      icon: "tack",
      onChoose: choose(() => decide.pin(!pinned)),
    },
    {
      key: "lock",
      label: locked ? "Unlock" : "Lock, so only you change it",
      icon: "lock",
      onChoose: choose(() => decide.lock(!locked)),
    },
  ];
  if (versions.length > (edit ? 0 : 1))
    entries.push({
      key: "back",
      label: "Go back to an earlier version",
      icon: "history",
      onChoose: onHistory,
    });
  if (spaces.length > 1 || spaceId !== null) {
    entries.push("line", {
      key: "every",
      label: "For every space",
      checked: spaceId === null,
      onChoose: choose(() => decide.limit(null)),
    });
    for (const space of spaces)
      entries.push({
        key: space.id,
        label: `Only for ${space.name}`,
        checked: space.id === spaceId,
        onChoose: choose(() => decide.limit(space.id)),
      });
  }
  return (
    <MenuButton
      label="More"
      ariaLabel="More"
      className="btn p-square"
      content={<Icon name="more" />}
      entries={entries}
    />
  );
}
