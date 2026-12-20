// Settings, Spaces (setup-you.js): your spaces, to add, rename and remove, and your labels beside them. Removing one
// that holds something offers to move it all to another space first, in the same change, so one Undo brings both back.

import { useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Line, Lines } from "@/components/surfaces";
import { holdsText, isEmpty, refusalText, type Space } from "@/routes/settings/data";
import { LabelsSection } from "@/routes/settings/labels";
import { Said, Section } from "@/routes/settings/parts";
import { RenameForm } from "@/routes/settings/rename";
import { spacesQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

const REFUSED = {
  space_name_taken: "There is a space by that name already.",
  space_not_empty: "Something is still in it: move it to another space first.",
  last_space: "This is your only space, so it stays.",
};

/** The card under a space that holds something: move it all to another space, or leave it. */
function RemovingCard({
  space,
  others,
  onMove,
  onClose,
}: {
  space: Space;
  others: Space[];
  onMove: (to: Space) => void;
  onClose: () => void;
}) {
  return (
    <section className="card decision" aria-label={`Move what is in ${space.name} first`}>
      <div>
        <h3>Move what is in {space.name} first</h3>
        <p className="muted">
          {space.name} holds {holdsText(space.holds)}. A space can be removed only when it&apos;s
          empty.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {others.map((to, i) => (
          <Button
            key={to.id}
            action="plan"
            autoFocus={i === 0}
            onClick={() => {
              onMove(to);
            }}
          >
            Move it all to {to.name}
          </Button>
        ))}
        <Button action="close" onClick={onClose}>
          Leave it
        </Button>
      </div>
    </section>
  );
}

function useSpaceWrites(say: (text: string) => void) {
  const write = useWrite();
  const run = (call: Parameters<typeof write>[0]) =>
    write(call).then(
      () => {
        say("");
        return true;
      },
      (error: unknown) => {
        say(refusalText(error, REFUSED));
        return false;
      },
    );
  return {
    add: (name: string) => run((init) => api.POST("/api/spaces", { body: { name }, ...init })),
    rename: (space: Space, name: string) =>
      run((init) =>
        api.PATCH("/api/spaces/{space_id}", {
          params: { path: { space_id: space.id } },
          body: { name },
          ...init,
        }),
      ),
    remove: (space: Space, to?: Space) =>
      run((init) =>
        api.DELETE("/api/spaces/{space_id}", {
          params: { path: { space_id: space.id }, query: { move_to: to?.id ?? null } },
          ...init,
        }),
      ),
  };
}

function AddSpace({ onAdd }: { onAdd: (name: string) => Promise<boolean> }) {
  const [name, setName] = useState("");
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!name.trim()) return;
    void onAdd(name.trim()).then((added) => {
      if (added) setName("");
    });
  };
  return (
    <form className="add" onSubmit={submit}>
      <Field
        label="Add a space"
        hideLabel
        placeholder="Name of a new space"
        value={name}
        maxLength={60}
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
      <Button action="add" type="submit">
        Add
      </Button>
    </form>
  );
}

function SpaceLine({
  space,
  only,
  onRename,
  onRemove,
}: {
  space: Space;
  only: boolean;
  onRename: () => void;
  onRemove: () => void;
}) {
  return (
    <Line
      wrap
      main={space.name}
      note={holdsText(space.holds)}
      end={
        <>
          <Button action="edit" small onClick={onRename}>
            Rename
          </Button>
          {only ? (
            <span className="small muted">Your only space, so it stays</span>
          ) : (
            <Button action="delete" small onClick={onRemove}>
              Remove
            </Button>
          )}
        </>
      }
    />
  );
}

/** A space's line, the field renaming it in its place, and the card removing it under it. */
function SpaceEntry({
  space,
  spaces,
  open,
  setOpen,
  writes,
}: {
  space: Space;
  spaces: Space[];
  open: "renaming" | "removing" | null;
  setOpen: (open: "renaming" | "removing" | null) => void;
  writes: ReturnType<typeof useSpaceWrites>;
}) {
  const close = () => {
    setOpen(null);
  };
  return (
    <>
      {open === "renaming" ? (
        <RenameForm
          label={`New name for ${space.name}`}
          name={space.name}
          maxLength={60}
          onSave={(name) => {
            close();
            void writes.rename(space, name);
          }}
          onClose={close}
        />
      ) : (
        <SpaceLine
          space={space}
          only={spaces.length === 1}
          onRename={() => {
            setOpen("renaming");
          }}
          onRemove={() => {
            if (isEmpty(space.holds)) void writes.remove(space);
            else setOpen("removing");
          }}
        />
      )}
      {open === "removing" && (
        <RemovingCard
          space={space}
          others={spaces.filter((other) => other.id !== space.id)}
          onMove={(to) => {
            close();
            void writes.remove(space, to);
          }}
          onClose={close}
        />
      )}
    </>
  );
}

function SpacesSection() {
  const { data: spaces = [] } = useQuery(spacesQuery);
  const [said, say] = useState("");
  // The space renamed or removed, and which
  const [open, setOpen] = useState<{ id: string; what: "renaming" | "removing" } | null>(null);
  const writes = useSpaceWrites(say);
  return (
    <Section title="Your spaces" sub="Each keeps its own accounts and rules. I plan them together.">
      <Lines>
        {spaces.map((space) => (
          <SpaceEntry
            key={space.id}
            space={space}
            spaces={spaces}
            open={open?.id === space.id ? open.what : null}
            setOpen={(what) => {
              setOpen(what && { id: space.id, what });
            }}
            writes={writes}
          />
        ))}
      </Lines>
      <AddSpace onAdd={writes.add} />
      {said && <Said text={said} />}
    </Section>
  );
}

export function SpacesPage() {
  return (
    <div className="two">
      <SpacesSection />
      <LabelsSection />
    </div>
  );
}
