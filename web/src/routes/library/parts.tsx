// What the pages of a skill and of a script share: their head, their history, and who uses them.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type ReactNode, useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Line, Lines } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { spacesQuery } from "@/shell/queries";
import { type Learned, pageOf, type ScriptPage, type SkillPage, titleOf } from "./data";
import { More } from "./menu";
import type { OneWrite } from "./use-sending";
import { decidedLine } from "./words";

const FACES = {
  skill: [
    { id: "page", label: "Page" },
    { id: "code", label: "File" },
  ],
  script: [
    { id: "page", label: "What it does" },
    { id: "code", label: "Code" },
  ],
};

export function Name({
  kind,
  name,
  children,
}: {
  kind: Learned;
  name: string;
  children?: ReactNode;
}) {
  return (
    <div>
      <p className="small muted">{kind === "skill" ? "Skills" : "Scripts"}</p>
      <h1>{titleOf(name)}</h1>
      {children}
    </div>
  );
}

export interface HeadProps {
  kind: Learned;
  page: SkillPage | ScriptPage;
  /** "Skill, used 11 times". */
  line: string;
  parked?: boolean;
  face: string;
  onFace: (face: string) => void;
  onEdit: () => void;
  history: boolean;
  onHistory: (open: boolean) => void;
  sending: OneWrite;
}

export function Head(props: HeadProps) {
  const { kind, page, line, parked = false, face, onFace, onEdit, history, onHistory } = props;
  const { data: spaces = [] } = useQuery(spacesQuery);
  const decided = decidedLine(page, spaces.find(({ id }) => id === page.space_id)?.name, parked);
  return (
    <div className="page-head">
      <Name kind={kind} name={page.name}>
        <p className="small muted">{line}</p>
        {decided && <p className="small">{decided}</p>}
      </Name>
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label="Show" segments={FACES[kind]} value={face} onChange={onFace} />
        <Button action="edit" onClick={onEdit}>
          Edit
        </Button>
        <Button
          action="history"
          aria-expanded={history}
          onClick={() => {
            onHistory(!history);
          }}
        >
          History
        </Button>
        <More
          kind={kind}
          page={page}
          sending={props.sending}
          onHistory={() => {
            onHistory(true);
          }}
        />
      </div>
    </div>
  );
}

/**
 * Its versions, the newest first. The first is the one in use, unless a change of yours is kept out of use. Opening it takes
 * the focus there.
 */
export function History({
  page: { versions, edit },
  busy,
  onGoBack,
}: {
  page: SkillPage | ScriptPage;
  busy: boolean;
  onGoBack: (id: string) => void;
}) {
  const format = useFormat();
  const inUse = (i: number) => i === 0 && edit === null;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  return (
    <section className="sec" aria-label="History">
      <h2 ref={heading} tabIndex={-1}>
        History
      </h2>
      {!versions.length && <p className="muted">Nothing changed yet.</p>}
      <Lines>
        {versions.map(({ id, at, summary }, i) => (
          <Line
            key={id}
            wrap
            main={summary}
            note={inUse(i) ? `${format.when(at)}. This is the one in use` : format.when(at)}
            end={
              !inUse(i) && (
                <Button
                  action="undo"
                  small
                  disabled={busy}
                  aria-label={`Go back to this: ${summary}, ${format.when(at)}`}
                  onClick={() => {
                    onGoBack(id);
                  }}
                >
                  Go back to this
                </Button>
              )
            }
          />
        ))}
      </Lines>
    </section>
  );
}

/** One that uses it, or that it uses: its page in the Brain. */
export function LearnedLink({
  kind,
  name,
  row = false,
}: {
  kind: Learned;
  name: string;
  /** Beside the page, a row of its own. */
  row?: boolean;
}) {
  return (
    <Link className={row ? "list-row" : "link"} to="/brain" search={{ open: pageOf(kind, name) }}>
      {titleOf(name)}
    </Link>
  );
}

export function UsedBy({ page }: { page: SkillPage | ScriptPage }) {
  const { routines, scripts, skills, rules } = {
    skills: [],
    rules: [],
    ...page,
    // A skill's are those it calls
    ...("code" in page ? {} : { scripts: [] }),
  };
  if (![routines, scripts, skills, rules].some(({ length }) => length)) return null;
  return (
    <section className="sec" aria-label="Used by">
      <h2>Used by</h2>
      <Lines>
        {routines.map(({ routine, name }) => (
          <Line
            key={routine}
            main={
              <Link className="link" to="/automations" search={{ open: `routine:${routine}` }}>
                {name}
              </Link>
            }
            note="A routine"
          />
        ))}
        {skills.map((name) => (
          <Line key={name} main={<LearnedLink kind="skill" name={name} />} note="A skill" />
        ))}
        {scripts.map((name) => (
          <Line key={name} main={<LearnedLink kind="script" name={name} />} note="A script" />
        ))}
        {rules.map((rule) => (
          <Line
            key={rule}
            main={
              <Link className="link" to="/settings/$page" params={{ page: "schedule-rules" }}>
                {rule}
              </Link>
            }
            note="Your rule for planning"
          />
        ))}
      </Lines>
    </section>
  );
}

export function TellMe() {
  return (
    <p className="small muted">
      Something wrong? Change it here, or{" "}
      <Link className="link" to="/chats" search={{ open: "new" }}>
        tell me
      </Link>
      .
    </p>
  );
}
