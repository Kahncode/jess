// What Jess learned, open in the Brain: a skill's page or a script's. A new one that waits has only its card.

import { useQuery } from "@tanstack/react-query";

import { ApiError } from "@/api/client";
import { type Learned, scriptQuery, skillQuery } from "./data";
import { Name } from "./parts";
import { ScriptPane } from "./script";
import { SkillPane } from "./skill";
import { useWaiting } from "./use-waiting";
import { Waiting } from "./waiting";

const isGone = (error: Error) => error instanceof ApiError && error.status === 404;

function NoPage({ kind, name, error }: { kind: Learned; name: string; error: Error }) {
  const waits = useWaiting(kind, name);
  const gone = isGone(error);
  if (gone && !waits) return null;
  if (gone && waits?.length)
    return (
      <>
        <Name kind={kind} name={name}>
          <p className="small muted">New, not in use</p>
        </Name>
        <Waiting kind={kind} name={name} isNew />
      </>
    );
  return (
    <p className="muted">
      {gone
        ? `I can't find this ${kind}. It may have been deleted.`
        : `I couldn't read this ${kind}.`}
    </p>
  );
}

function Skill({ name }: { name: string }) {
  const { data: page, error } = useQuery(skillQuery(name));
  // One that can't be read again stays as it was read
  if (error && (!page || isGone(error))) return <NoPage kind="skill" name={name} error={error} />;
  return page && <SkillPane page={page} />;
}

function Script({ name }: { name: string }) {
  const { data: page, error } = useQuery(scriptQuery(name));
  // One that can't be read again stays as it was read
  if (error && (!page || isGone(error))) return <NoPage kind="script" name={name} error={error} />;
  return page && <ScriptPane page={page} />;
}

export function LearnedPane({ kind, name }: { kind: Learned; name: string }) {
  return kind === "skill" ? <Skill name={name} /> : <Script name={name} />;
}
