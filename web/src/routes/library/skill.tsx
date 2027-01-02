// A skill's page in the Brain (jess-brain-1-files.js, "A skill"): when Jess uses it and how, what it was checked
// against and who uses it; or its file. A change of yours that can't be used is kept, and the last good one goes on.

import { useState } from "react";

import { Command } from "@/components/command";
import { Markdown, MarkdownLine } from "@/components/markdown";
import { Dot, Line, Lines, type Status, Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { Changed } from "./changed";
import type { SkillPage } from "./data";
import { SkillForm } from "./forms";
import { Head, History, LearnedLink, Name, TellMe, UsedBy } from "./parts";
import { useEdit } from "./use-edit";
import { useOneWrite } from "./use-sending";
import { useSaving } from "./use-saving";
import { Waiting } from "./waiting";
import { answerWord, skillLine, skillProblem } from "./words";
import { useLearnedWrites } from "./writes";

function checked(passed: boolean | null): [Status, string] {
  if (passed === null) return ["idle", "Not checked yet"];
  return passed ? ["done", "Passes"] : ["failed", "Doesn't pass"];
}

/** Its recorded example, and what its answer must be. */
function CheckedAgainst({ example }: Pick<SkillPage, "example">) {
  if (!example) return null;
  const [status, word] = checked(example.passed);
  return (
    <section className="sec" aria-label="Checked against">
      <h2>Checked against</h2>
      <Lines>
        <Line
          wrap
          main={example.given}
          note={example.answers
            .map(({ asks, must_be: mustBe }) => `${asks} It must be: ${answerWord(mustBe)}.`)
            .join(" ")}
          end={
            <span className="small flex items-center gap-2">
              <Dot status={status} />
              {word}
            </span>
          }
        />
      </Lines>
    </section>
  );
}

function NotInUse({ page: { edit, text } }: { page: SkillPage }) {
  if (!edit) return null;
  return (
    <section className="card" aria-label="Your change isn't in use">
      <div>
        <h3>Your change isn&apos;t in use</h3>
        <p className="muted">
          {text
            ? "The last good one goes on, as below. "
            : "I don't use this skill until it is mended. "}
          Yours is kept: Edit opens it.
        </p>
      </div>
      <p>{skillProblem(edit.problem)}</p>
    </section>
  );
}

function Body({ page, face }: { page: SkillPage; face: string }) {
  if (face === "code")
    return page.file === null ? (
      <p className="muted">It has no file in use.</p>
    ) : (
      <Command>{page.file}</Command>
    );
  return (
    <>
      {page.failing && (
        <Warning>
          It went wrong the last times I used it. Look at its steps, or tell me what to change.
        </Warning>
      )}
      {page.text && (
        <div className="grid gap-3">
          <p className="read">
            <MarkdownLine text={page.text.description} />
          </p>
          <Markdown page text={page.text.body} />
        </div>
      )}
      <CheckedAgainst example={page.example} />
      <UsedBy page={page} />
    </>
  );
}

function Calls({ scripts }: Pick<SkillPage, "scripts">) {
  if (!scripts.length) return null;
  return (
    <div className="group linked" role="group" aria-label="Scripts it uses">
      <span className="label">Scripts it uses</span>
      {scripts.map((name) => (
        <LearnedLink key={name} kind="script" name={name} row />
      ))}
    </div>
  );
}

const NOTHING = { description: "", body: "" };

export function SkillPane({ page }: { page: SkillPage }) {
  const { name, version } = page;
  const format = useFormat();
  const [face, setFace] = useState("page");
  const [history, setHistory] = useState(false);
  const sending = useOneWrite();
  const { skill: writes } = useLearnedWrites("skill", name);
  const edit = useEdit(`skill:${name}`, NOTHING);
  const { save, saving } = useSaving(edit, version, writes.save);
  if (edit.value)
    return (
      <>
        <Name kind="skill" name={name} />
        <SkillForm
          title={name}
          edit={edit.value}
          onType={edit.set}
          onSave={save}
          onLeave={() => {
            edit.set(null);
          }}
          sending={saving}
        />
      </>
    );
  return (
    <>
      <Head
        kind="skill"
        page={page}
        line={skillLine(format, page)}
        parked={page.parked}
        face={face}
        onFace={setFace}
        history={history}
        onHistory={setHistory}
        sending={sending}
        onEdit={() => {
          const { description, body } = page.edit ?? page.text ?? NOTHING;
          edit.set({ text: { description, body }, base: version });
        }}
      />
      <div className="aside">
        <div className="page">
          {sending.refused && <Warning>{sending.refused}</Warning>}
          <Waiting kind="skill" name={name} />
          <Changed change={page.last_change} sending={sending} />
          <NotInUse page={page} />
          {history && (
            <History
              page={page}
              busy={sending.busy}
              onGoBack={(id) => void sending.run(() => writes.goBack(id))}
            />
          )}
          <Body page={page} face={face} />
        </div>
        <div className="page beside">
          <Calls scripts={page.scripts} />
          <TellMe />
        </div>
      </div>
    </>
  );
}
