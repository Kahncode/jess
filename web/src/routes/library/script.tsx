// A script's page in the Brain (jess-brain-1-files.js, "A script"): what it does in words, who uses it and its tests. Its
// code is behind its own button. One that fails its checks is kept, and the last one that passed goes on running.

import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { Command } from "@/components/command";
import { Dot, Line, Lines, Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { Changed } from "./changed";
import type { ScriptPage } from "./data";
import { ScriptForm } from "./forms";
import { Head, History, Name, TellMe, UsedBy } from "./parts";
import { useEdit } from "./use-edit";
import { useOneWrite } from "./use-sending";
import { useSaving } from "./use-saving";
import { Waiting } from "./waiting";
import { scriptLine, testsWord } from "./words";
import { type CodeText, useLearnedWrites } from "./writes";

function Tests({ page: { tests_count: count, checked_at: at } }: { page: ScriptPage }) {
  const format = useFormat();
  return (
    <section className="sec" aria-label="Tests">
      <h2>Tests</h2>
      <Lines>
        <Line
          main={count ? testsWord(count) : "No tests of its own"}
          note={at ? `Last run ${format.when(at)}` : "Not run yet"}
          end={
            at &&
            count > 0 && (
              <span className="small flex items-center gap-2">
                <Dot status="done" />
                {count === 1 ? "Passes" : "All pass"}
              </span>
            )
          }
        />
      </Lines>
    </section>
  );
}

function NotInUse({ page, onCode }: { page: ScriptPage; onCode: () => void }) {
  if (!page.edit) return null;
  const checked = page.edit.problem !== null;
  return (
    <section className="card" aria-label="Your change isn't in use">
      <div>
        <h3>Your change isn&apos;t in use</h3>
        <p className="muted">
          {checked ? "It didn't pass its checks." : "It hasn't been checked yet."}{" "}
          {page.code === null
            ? "This script doesn't run until it passes."
            : "The last one that passed goes on running."}{" "}
          Yours is kept: Edit opens it
          {checked && (
            <>
              , or{" "}
              <button type="button" className="link" onClick={onCode}>
                see what went wrong
              </button>
            </>
          )}
          .
        </p>
      </div>
    </section>
  );
}

/** What it would reach that you never allowed: Jess asks before it does. */
function WaitsFor({ hosts }: { hosts: readonly string[] }) {
  if (!hosts.length) return null;
  return (
    <section className="card" aria-label="It waits for you">
      <div>
        <h3>It waits for you</h3>
        <p className="muted">
          It isn&apos;t in use until it may reach {hosts.join(", ")}. I ask when I need it. What you
          allowed is in{" "}
          <Link className="link" to="/settings/$page" params={{ page: "skills-and-scripts" }}>
            Settings
          </Link>
          .
        </p>
      </div>
    </section>
  );
}

function Code({ page }: { page: ScriptPage }) {
  return (
    <>
      {page.edit?.problem && (
        <section className="sec" aria-label="What went wrong">
          <h2>What went wrong</h2>
          <Command wrap>{page.edit.problem}</Command>
        </section>
      )}
      {page.code === null ? (
        <p className="muted">It has no code in use.</p>
      ) : (
        <Command>{page.code}</Command>
      )}
      {page.tests && (
        <section className="sec" aria-label="Its tests">
          <h2>Its tests</h2>
          <Command>{page.tests}</Command>
        </section>
      )}
    </>
  );
}

const NOTHING: CodeText = { code: "", tests: "" };

export function ScriptPane({ page }: { page: ScriptPage }) {
  const { name, version } = page;
  const [face, setFace] = useState("page");
  const [history, setHistory] = useState(false);
  const sending = useOneWrite();
  const { script: writes } = useLearnedWrites("script", name);
  const edit = useEdit(`script:${name}`, NOTHING);
  const { save, saving } = useSaving(edit, version, writes.save);
  if (edit.value)
    return (
      <>
        <Name kind="script" name={name} />
        <ScriptForm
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
        kind="script"
        page={page}
        line={scriptLine(page)}
        face={face}
        onFace={setFace}
        history={history}
        onHistory={setHistory}
        sending={sending}
        onEdit={() => {
          const { code, tests } = page.edit ?? page;
          edit.set({ text: { code: code ?? "", tests: tests ?? "" }, base: version });
        }}
      />
      <div className="aside">
        <div className="page">
          {sending.refused && <Warning>{sending.refused}</Warning>}
          <Waiting kind="script" name={name} />
          <Changed change={page.last_change} sending={sending} />
          <NotInUse
            page={page}
            onCode={() => {
              setFace("code");
            }}
          />
          <WaitsFor hosts={page.waits_for} />
          {history && (
            <History
              page={page}
              busy={sending.busy}
              onGoBack={(id) => void sending.run(() => writes.goBack(id, version))}
            />
          )}
          {face === "code" ? (
            <Code page={page} />
          ) : (
            <>
              <p className="read said">{page.description || "It doesn't say what it does."}</p>
              <UsedBy page={page} />
              <Tests page={page} />
            </>
          )}
        </div>
        <div className="page beside">
          <TellMe />
        </div>
      </div>
    </>
  );
}
