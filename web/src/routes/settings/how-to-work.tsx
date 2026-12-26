// Settings, How to work with me (setup-notices.js; features §6, §16b; D106, D112): how to work together and how to judge
// your tasks, for you and for a space, then the soul file, how you want Jess to talk. A strict line you saved is offered
// as a schedule rule under the page it is on.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines } from "@/components/surfaces";
import { useInbox } from "@/routes/inbox/data";
import { PageEditor } from "@/routes/settings/page-editor";
import { Section } from "@/routes/settings/section";
import { Answers } from "@/routes/today/answers";
import { liveQuery } from "@/shell/live";
import { spacesQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

type Space = Schemas["SpaceListed"];

const HERE = "/settings/how-to-work-with-me";
const NOTHING: Schemas["WorkingText"] = { together: "", judging: "", revision_id: null };

const soulQuery = liveQuery({
  queryKey: ["soul"],
  queryFn: async () => dataOf(await api.GET("/api/agreement/soul")),
  tables: ["agreement_docs"],
});
const workingQuery = liveQuery({
  queryKey: ["working"],
  queryFn: async () => dataOf(await api.GET("/api/agreement/working")),
  tables: ["agreement_docs", "spaces"],
});

/** The lines of this page offered as rules (jess/commands/agreement/strict.py). */
function Offers({ space }: { space: string | null }) {
  const page = `agreement.rule:${space ?? "yours"}:`;
  const { cards } = useInbox();
  return (
    <Answers cards={cards.filter(({ card }) => card.matter_key.startsWith(page))} back={HERE} />
  );
}

/** Yours, or a space's with `space`. */
function Working({
  text,
  cap,
  space,
}: {
  text: Schemas["WorkingText"];
  cap: number;
  space?: Space;
}) {
  const write = useWrite();
  const queryClient = useQueryClient();
  const only = space ? ` in ${space.name}` : "";
  const id = space?.id ?? null;
  return (
    <>
      <PageEditor
        fields={[
          { name: "together", label: `Working together${only}`, shown: true },
          { name: "judging", label: `How to judge my tasks${only}`, shown: true },
        ]}
        texts={text}
        revision={text.revision_id ?? null}
        cap={cap}
        onSave={async ({ together, judging }, base) => {
          const body = { together, judging, base_revision_id: base, space_id: id };
          const written = await write((init) =>
            api.PUT("/api/agreement/working", { body, ...init }),
          );
          queryClient.setQueryData(workingQuery.queryKey, written.value);
        }}
        onReload={() => queryClient.invalidateQueries({ queryKey: workingQuery.queryKey })}
      />
      <Offers space={id} />
    </>
  );
}

function Soul({ soul }: { soul: Schemas["SoulView"] }) {
  const write = useWrite();
  const queryClient = useQueryClient();
  return (
    <PageEditor
      fields={[{ name: "body", label: "Voice and character" }]}
      texts={soul}
      revision={soul.revision_id ?? null}
      cap={soul.cap}
      onSave={async ({ body }, base) => {
        const written = await write((init) =>
          api.PUT("/api/agreement/soul", { body: { body, base_revision_id: base }, ...init }),
        );
        queryClient.setQueryData(soulQuery.queryKey, written.value);
      }}
      onReload={() => queryClient.invalidateQueries({ queryKey: soulQuery.queryKey })}
    />
  );
}

/** Each space's own page, those you are adding included, then what adds one. */
function OfSpaces({ working, spaces }: { working: Schemas["WorkingView"]; spaces: Space[] }) {
  const [adding, setAdding] = useState<string[]>([]);
  const textOf = (id: string) => working.spaces.find(({ space_id }) => space_id === id);
  // An emptied one is none, though a save still starts from its version
  const has = ({ id }: Space) => {
    const text = textOf(id);
    return adding.includes(id) || Boolean(text?.together) || Boolean(text?.judging);
  };
  const without = spaces.filter((space) => !has(space));
  return (
    <>
      {spaces.filter(has).map((space) => (
        <Section
          key={space.id}
          title={`Only in ${space.name}`}
          about="I read it after the one above. Empty it to remove it."
        >
          <Working text={textOf(space.id) ?? NOTHING} cap={working.cap} space={space} />
        </Section>
      ))}
      {without.length > 0 && (
        <Lines>
          <Line
            main="Different in one space?"
            note="A space can add its own page. I read it after this one."
            wrap
            end={without.map(({ id, name }) => (
              <Button
                key={id}
                action="add"
                onClick={() => {
                  setAdding([...adding, id]);
                }}
              >
                Add one for {name}
              </Button>
            ))}
          />
        </Lines>
      )}
    </>
  );
}

export function HowToWork() {
  const { data: soul } = useQuery(soulQuery);
  const { data: working } = useQuery(workingQuery);
  const { data: spaces } = useQuery(spacesQuery);
  if (!soul || !working || !spaces) return null;
  return (
    <div className="page max-w-[720px]">
      <Section
        title="How to work with me"
        about="I started it with what suits most people. Change any of it."
      >
        <Working text={working.yours} cap={working.cap} />
      </Section>
      <OfSpaces working={working} spaces={spaces} />
      <Section title="Voice and character" about="Optional. Leave it empty and I stay plain.">
        <Soul soul={soul} />
      </Section>
    </div>
  );
}
