// The folders Jess sees in Drive (setup-home-route.js, What I see in Drive): each by the name it has now at Google, and
// one more by its link. A list of all your folders is what the vault keeps from Jess, so you bring the link.

import { type SubmitEvent, useState } from "react";

import type { Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Line, Lines, Warning } from "@/components/surfaces";
import { folderIdOf } from "@/routes/connect/drive-data";
import { Section } from "@/routes/settings/section";
import { useFocusInside } from "@/shell/focus";

// As the API takes (shared/drive_contract.py)
const MOST = 50;
const ABOUT =
  "Google can't limit me to folders, so it will say that I can read everything. My vault refuses the rest.";
const ENDING = 4;

/** What Google says of the folders: `waiting` before it answers, `signIn` while it isn't allowed. */
export type Names = readonly Schemas["PickedFolder"][] | "waiting" | "signIn" | "failed";

/** "With what is in it, 23 files": without the number when Google didn't tell. */
function insideSaid({ files, more }: Schemas["PickedFolder"]): string {
  const about = "With what is in it";
  if (files === null) return about;
  const count = `${String(files)} file${files === 1 ? "" : "s"}`;
  return `${about}, ${more ? "more than " : ""}${count}`;
}

function folderWords(id: string, names: Names): { name: string; note: string } {
  const unnamed = `A folder whose link ends in ${id.slice(-ENDING)}`;
  if (names === "waiting") return { name: unnamed, note: "Reading its name" };
  if (names === "signIn")
    return { name: unnamed, note: "I can read its name once you sign in at Google" };
  if (names === "failed") return { name: unnamed, note: "I can't read its name just now" };
  const found = names.find((each) => each.id === id);
  if (!found) return { name: unnamed, note: "Reading its name" };
  return found.name
    ? { name: found.name, note: insideSaid(found) }
    : { name: unnamed, note: "I can't find it. It was deleted, or this account can't open it" };
}

function AddFolder({
  folders,
  busy,
  onAdd,
  onClose,
}: {
  folders: readonly string[];
  busy: boolean;
  /** Whether it was saved. */
  onAdd: (id: string) => Promise<boolean>;
  onClose: () => void;
}) {
  const form = useFocusInside();
  const [typed, setTyped] = useState("");
  const [wrong, setWrong] = useState("");
  const add = async () => {
    const id = folderIdOf(typed);
    if (!id)
      setWrong("That isn't a folder's link. In Drive, open the folder and copy its address.");
    else if (folders.includes(id)) setWrong("That folder is in the list already.");
    else if (await onAdd(id)) onClose();
  };
  return (
    <form
      ref={form}
      className="grid gap-3"
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        void add();
      }}
    >
      <Field
        label="The folder's link"
        placeholder="https://drive.google.com/drive/folders/"
        hint="Open the folder in Drive, and copy its address."
        value={typed}
        maxLength={500}
        required
        autoComplete="off"
        onChange={(event) => {
          setTyped(event.target.value);
          setWrong("");
        }}
      />
      {wrong && <Warning>{wrong}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="add" disabled={busy}>
          Add
        </Button>
        <Button action="close" onClick={onClose}>
          Close
        </Button>
      </div>
    </form>
  );
}

export function DriveFolders({
  folders,
  names,
  busy,
  onChange,
}: {
  folders: readonly string[];
  names: Names;
  busy: boolean;
  onChange: (folders: string[]) => Promise<boolean>;
}) {
  const [adding, setAdding] = useState(false);
  return (
    <Section title="Folders" about={ABOUT}>
      {folders.length > 0 && (
        <Lines>
          {folders.map((id) => {
            const { name, note } = folderWords(id, names);
            return (
              <Line
                key={id}
                main={name}
                note={note}
                end={
                  <Button
                    action="delete"
                    small
                    disabled={busy}
                    aria-label={`Remove: ${name}`}
                    onClick={() => void onChange(folders.filter((each) => each !== id))}
                  >
                    Remove
                  </Button>
                }
              />
            );
          })}
        </Lines>
      )}
      {adding ? (
        <AddFolder
          folders={folders}
          busy={busy}
          onAdd={(id) => onChange([...folders, id])}
          onClose={() => {
            setAdding(false);
          }}
        />
      ) : (
        folders.length < MOST && (
          <div>
            <Button
              action="add"
              onClick={() => {
                setAdding(true);
              }}
            >
              Add a folder
            </Button>
          </div>
        )
      )}
    </Section>
  );
}
