// Labels, on Settings, Spaces (setup-you.js): those in use, with how many tasks carry each, to rename or remove. They
// have no Add: one exists as soon as a task uses it. Renaming one to the name of another offers to merge them.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { type Label, labelsQuery, refusalText } from "@/routes/settings/data";
import { Said, Section } from "@/routes/settings/parts";
import { RenameForm } from "@/routes/settings/rename";
import { useWrite } from "@/shell/undo-context";

/** A rename refused for a name another label has: merge into that one, or leave it. */
interface Merging {
  label: Label;
  into: Label;
}

function MergeCard({
  merging,
  onMerge,
  onClose,
}: {
  merging: Merging;
  onMerge: () => void;
  onClose: () => void;
}) {
  const { label, into } = merging;
  return (
    <section className="card decision" aria-label={`Merge ${label.name} into ${into.name}?`}>
      <div>
        <h3>
          Merge {label.name} into {into.name}?
        </h3>
        <p className="muted">
          There is a label named {into.name} already. Merging puts {into.name} on every task that
          has {label.name}, then removes {label.name}.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" autoFocus onClick={onMerge}>
          Merge them
        </Button>
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </section>
  );
}

function LabelLine({
  label,
  onRename,
  onRemove,
}: {
  label: Label;
  onRename: () => void;
  onRemove: () => void;
}) {
  return (
    <Line
      main={label.name}
      end={
        <>
          <span className="small muted num" aria-label={`${String(label.items)} tasks`}>
            {label.items}
          </span>
          <Button
            action="edit"
            small
            square
            aria-label={`Rename ${label.name}`}
            onClick={onRename}
          />
          <Button
            action="delete"
            small
            square
            aria-label={`Remove ${label.name}`}
            onClick={onRemove}
          />
        </>
      }
    />
  );
}

function useLabelWrites(all: readonly Label[], say: (text: string) => void) {
  const write = useWrite();
  const path = (label: Label) => ({ params: { path: { label_id: label.id } } });
  const failed = (error: unknown) => {
    say(refusalText(error, { label_name_taken: "There is a label by that name already." }));
  };
  return {
    /** Renames it, or gives the label that has the name already. */
    rename: async (label: Label, name: string): Promise<Label | null> => {
      const into = all.find(
        (l) =>
          l.state === "in_use" && l.id !== label.id && l.name.toLowerCase() === name.toLowerCase(),
      );
      if (into) return into;
      await write((init) =>
        api.PATCH("/api/labels/{label_id}", { ...path(label), body: { name }, ...init }),
      ).then(() => {
        say("");
      }, failed);
      return null;
    },
    merge: ({ label, into }: Merging) =>
      write((init) =>
        api.POST("/api/labels/{label_id}/merge", {
          ...path(label),
          body: { into_label_id: into.id },
          ...init,
        }),
      ).then(() => {
        say("");
      }, failed),
    remove: (label: Label) =>
      write((init) => api.DELETE("/api/labels/{label_id}", { ...path(label), ...init })).then(
        () => {
          say("");
        },
        failed,
      ),
  };
}

/** A label's line, the field renaming it in its place, and the card merging it under it. */
function LabelEntry({
  label,
  renaming,
  merging,
  setRenaming,
  setMerging,
  writes,
}: {
  label: Label;
  renaming: boolean;
  merging: Merging | null;
  setRenaming: (on: boolean) => void;
  setMerging: (merging: Merging | null) => void;
  writes: ReturnType<typeof useLabelWrites>;
}) {
  const rename = async (name: string) => {
    setRenaming(false);
    const into = await writes.rename(label, name);
    if (into) setMerging({ label, into });
  };
  return (
    <>
      {renaming ? (
        <RenameForm
          label={`New name for ${label.name}`}
          name={label.name}
          maxLength={40}
          onSave={(name) => void rename(name)}
          onClose={() => {
            setRenaming(false);
          }}
        />
      ) : (
        <LabelLine
          label={label}
          onRename={() => {
            setMerging(null);
            setRenaming(true);
          }}
          onRemove={() => void writes.remove(label)}
        />
      )}
      {merging && (
        <MergeCard
          merging={merging}
          onMerge={() => {
            setMerging(null);
            void writes.merge(merging);
          }}
          onClose={() => {
            setMerging(null);
          }}
        />
      )}
    </>
  );
}

export function LabelsSection() {
  const { data: labels = [] } = useQuery(labelsQuery);
  const [said, say] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const [merging, setMerging] = useState<Merging | null>(null);
  const writes = useLabelWrites(labels, say);
  return (
    <Section
      title="Labels"
      sub="Add one on any task, or ask me. I label what I add, and suggest a new one when none of yours fits."
    >
      <Lines>
        {labels
          .filter((label) => label.state === "in_use")
          .map((label) => (
            <LabelEntry
              key={label.id}
              label={label}
              renaming={renaming === label.id}
              merging={merging?.label.id === label.id ? merging : null}
              setRenaming={(on) => {
                setRenaming(on ? label.id : null);
              }}
              setMerging={setMerging}
              writes={writes}
            />
          ))}
      </Lines>
      <p className="small muted">Removing a label leaves its tasks where they are.</p>
      {said && <Said text={said} />}
    </Section>
  );
}
