// Settings, Skills and scripts (setup-skills.js; features §17): the changes that wait for you, how often Jess keeps them in
// order, the services scripts may use, and the skills parked. What each one is, and what can be done with it, is on its page in the Brain.

import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Line, Lines, Warning } from "@/components/surfaces";
import {
  type Draft,
  draftsQuery,
  pageOf,
  scriptsQuery,
  type Skill,
  skillsQuery,
  titleOf,
} from "@/routes/library/data";
import { Said } from "@/routes/library/waiting";
import { whyAsked } from "@/routes/library/words";
import { Section } from "@/routes/settings/parts";
import { InOrder } from "@/routes/settings/in-order";
import { Services } from "@/routes/settings/script-services";
import { useSending } from "@/routes/settings/use-sending";
import { useFormat } from "@/shell/format";
import { useWrite } from "@/shell/undo-context";

const counted = (many: number, one: string) => `${String(many)} ${one}${many === 1 ? "" : "s"}`;

/** Why it waits, in a line. */
function whyItWaits({ kind, from_outside: outside, of_release: ofRelease }: Draft): string {
  if (ofRelease) return `A ${kind} that came with me. You and the update changed the same line`;
  if (outside) return `A ${kind}. Learned from someone else's words, so I ask first`;
  return kind === "script"
    ? "A script. It would do something new"
    : "A skill. It would change how I do this";
}

function WaitingChange({ draft }: { draft: Draft }) {
  const navigate = useNavigate();
  const [name, ...others] = draft.names;
  if (!name) return <SharedChange draft={draft} />;
  const title = titleOf(name);
  return (
    <Line
      wrap
      main={others.length ? `${title}, and ${String(others.length)} more` : title}
      note={whyItWaits(draft)}
      end={
        <Button
          action="show"
          small
          aria-label={`Open: ${title}`}
          onClick={() =>
            void navigate({ to: "/brain", search: { open: pageOf(draft.kind, name) } })
          }
        >
          Open
        </Button>
      }
    />
  );
}

/** A change to what scripts share has no page in the Brain: it is answered here. */
function SharedChange({ draft }: { draft: Draft }) {
  const write = useWrite();
  const { busy, refused, send } = useSending();
  const at = { params: { path: { draft_id: draft.id } } };
  const answer = (
    path: "/api/library/drafts/{draft_id}/use" | "/api/library/drafts/{draft_id}/drop",
  ) => void send(() => write((init) => api.POST(path, { ...at, ...init })));
  return (
    <div className="grid gap-2">
      <Line
        wrap
        main="What scripts share"
        note={[draft.why, whyAsked(draft)].filter(Boolean).join(" ")}
        end={
          <>
            <Button
              action="confirm"
              small
              disabled={busy}
              aria-label={`Use it: ${draft.why}`}
              onClick={() => {
                answer("/api/library/drafts/{draft_id}/use");
              }}
            >
              Use it
            </Button>
            <Button
              action="delete"
              small
              disabled={busy}
              aria-label={`Drop it: ${draft.why}`}
              onClick={() => {
                answer("/api/library/drafts/{draft_id}/drop");
              }}
            >
              Drop it
            </Button>
          </>
        }
      />
      <Said draft={draft} />
      {refused && <Warning>{refused}</Warning>}
    </div>
  );
}

function Waiting() {
  const { data: drafts } = useQuery(draftsQuery);
  if (!drafts) return null;
  return (
    <Section
      title="Waiting for you"
      sub="I use my own changes at once. These need you, and are in your Inbox too."
    >
      {drafts.length ? (
        <Lines>
          {drafts.map((draft) => (
            <WaitingChange key={draft.id} draft={draft} />
          ))}
        </Lines>
      ) : (
        <p className="muted none">Nothing waits for you.</p>
      )}
    </Section>
  );
}

function Parked({ skills }: { skills: readonly Skill[] }) {
  const format = useFormat();
  const write = useWrite();
  const { busy, refused, send } = useSending();
  const bringBack = (name: string) =>
    send(() =>
      write(
        (init) =>
          api.POST("/api/library/skills/{name}/bring-back", {
            params: { path: { name } },
            ...init,
          }),
        () => `${titleOf(name)} is back`,
      ),
    );
  return (
    <Section
      title="Parked"
      sub="Not used for 90 days. Nothing is deleted, and I bring one back when it is needed."
    >
      {refused && <Warning>{refused}</Warning>}
      {skills.length ? (
        <Lines>
          {skills.map(({ name, last_used: used }) => (
            <Line
              key={name}
              main={titleOf(name)}
              note={`A skill, ${used ? `last used ${format.date(used)}` : "never used"}`}
              end={
                <Button
                  action="undo"
                  small
                  disabled={busy}
                  aria-label={`Bring back: ${titleOf(name)}`}
                  onClick={() => void bringBack(name)}
                >
                  Bring back
                </Button>
              }
            />
          ))}
        </Lines>
      ) : (
        <p className="muted none">Nothing is parked.</p>
      )}
    </Section>
  );
}

export function SkillsAndScripts() {
  const { data: skills } = useQuery(skillsQuery);
  const { data: scripts } = useQuery(scriptsQuery);
  return (
    <div className="two">
      <div className="page">
        <Waiting />
        <InOrder />
      </div>
      <div className="page">
        <Services />
        {skills && <Parked skills={skills.filter(({ parked }) => parked)} />}
        {skills && scripts && (
          <p className="small muted">
            All of them are in the{" "}
            <Link className="link" to="/brain">
              Brain
            </Link>
            : {counted(skills.length, "skill")}, {counted(scripts.length, "script")}.
          </p>
        )}
      </div>
    </div>
  );
}
