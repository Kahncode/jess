// The files, beside the open one: what is always in mind on top, then each folder with its pages, then the skills and
// the scripts.

import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import type { Schemas } from "@/api/client";
import { Icon } from "@/components/icon";
import { type LearnedFolder, useLearnedFolders } from "@/routes/library/folders";
import { useShortcut } from "@/shell/shortcut-registry";
import { folderWord } from "./words";

// The pages a folder shows until you ask for the rest
const FIRST = 30;
const OPEN_AT_FIRST = new Set(["people", "companies"]);

type Open = (path: string, replace?: boolean) => void;

function Row({
  path,
  name,
  note,
  open,
  onOpen,
}: {
  path: string;
  name: string;
  note?: string | undefined;
  open: string | null;
  onOpen: Open;
}) {
  return (
    <button
      type="button"
      className="list-row"
      data-page={path}
      aria-current={path === open ? "true" : undefined}
      onClick={() => {
        onOpen(path);
      }}
    >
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

function FolderRows({
  folder,
  open,
  onOpen,
}: {
  folder: LearnedFolder;
  open: string | null;
  onOpen: Open;
}) {
  const holds = folder.pages.findIndex(({ path }) => path === open);
  const [unfolded, setUnfolded] = useState<boolean | null>(null);
  const [all, setAll] = useState(false);
  const shown = all ? folder.pages : folder.pages.slice(0, Math.max(FIRST, holds + 1));
  const more = folder.pages.length - shown.length;
  return (
    <details
      open={unfolded ?? (holds >= 0 || OPEN_AT_FIRST.has(folder.path))}
      onToggle={(event) => {
        setUnfolded(event.currentTarget.open);
      }}
    >
      <summary>
        <Icon name="folder" />
        <span className="grow">{folder.name}</span>
        <span className="small muted num">{folder.count}</span>
      </summary>
      <div>
        {shown.map(({ path, name, note }) => (
          <Row key={path} path={path} name={name} note={note} open={open} onOpen={onOpen} />
        ))}
        {more > 0 && (
          <button
            type="button"
            className="list-row"
            onClick={() => {
              setAll(true);
            }}
          >
            <span className="muted">{more} more</span>
          </button>
        )}
      </div>
    </details>
  );
}

/** `j` and `k` open the next and the previous page of those unfolded, and take the focus to its row. */
function useMoving(onOpen: Open) {
  const move = (step: number) => {
    const rows = [...document.querySelectorAll<HTMLElement>(".tree [data-page]")].filter(
      (row) => !row.closest("details:not([open])"),
    );
    const next = rows[rows.findIndex((row) => row.hasAttribute("aria-current")) + step];
    if (!next?.dataset.page) return;
    onOpen(next.dataset.page, true);
    next.focus();
    next.scrollIntoView({ block: "nearest" });
  };
  useShortcut("next", () => {
    move(1);
  });
  useShortcut("previous", () => {
    move(-1);
  });
}

/** `open`: the page beside it; null while there is none. */
export function Tree({
  brain,
  open,
  onOpen,
}: {
  brain: Schemas["BrainView"];
  open: string | null;
  onOpen: Open;
}) {
  const navigate = useNavigate();
  const learned = useLearnedFolders();
  useMoving(onOpen);
  const folders = [
    ...brain.folders.map((folder) => ({ ...folder, name: folderWord(folder) })),
    ...learned,
  ];
  return (
    <>
      <div className="group" role="group" aria-label="Always in mind">
        <span className="label">Always in mind</span>
        <Row path={brain.core_facts} name="Core facts" open={open} onOpen={onOpen} />
        <button
          type="button"
          className="list-row"
          onClick={() =>
            void navigate({ to: "/settings/$page", params: { page: "how-to-work-with-me" } })
          }
        >
          <span>How to work with me</span>
        </button>
      </div>
      <div className="group" role="group" aria-label="Files">
        <span className="label">Files</span>
        {folders.map((folder) => (
          <FolderRows key={folder.path} folder={folder} open={open} onOpen={onOpen} />
        ))}
      </div>
    </>
  );
}
