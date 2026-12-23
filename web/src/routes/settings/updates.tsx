// Settings → Updates (setup-updates.js; tech §1.10): the version running and the one waiting, whether a new one
// installs at night by itself or asks first, the command that installs one at once, and what happened to each before.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { useState } from "react";

import { api, type Schemas } from "@/api/client";
import { Command } from "@/components/command";
import { Line, Lines } from "@/components/surfaces";
import { ReleaseNotes } from "@/routes/settings/release-notes";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";
import { updatesQuery } from "@/shell/queries";
import { useWrite } from "@/shell/undo-context";

type Updates = Schemas["UpdatesView"];
type Entry = Updates["history"][number];
type Mode = Schemas["UpdateMode"];

const MODES: { id: Mode; label: string; note: string }[] = [
  { id: "auto", label: "Install it at night", note: "At night. I'm away for about two minutes" },
  { id: "ask", label: "Ask me first", note: "One card in your inbox for each version" },
];

function Version({ updates }: { updates: Updates }) {
  const format = useFormat();
  const { installed_at: at, waiting } = updates;
  return (
    <Section
      title={
        <>
          Version <span className="num">{updates.version}</span>
        </>
      }
    >
      <p>
        {at && `Installed on ${format.date(at)} at ${format.time(at)}. `}
        {!waiting ? (
          "Nothing newer yet."
        ) : waiting.answer === "install" ? (
          <>
            <b>{waiting.version}</b> installs tonight.
          </>
        ) : (
          <>
            <b>{waiting.version} is ready</b> and waits for your answer in the{" "}
            <Link className="link" to="/inbox">
              Inbox
            </Link>
            .
          </>
        )}
      </p>
    </Section>
  );
}

function WhenOut({ mode }: { mode: Mode }) {
  const write = useWrite();
  const choose = (chosen: Mode) => {
    if (chosen === mode) return;
    void write((init) =>
      // Only what changes: the generated type calls a field with a default required, the API doesn't
      api.PATCH("/api/settings", {
        body: { update_mode: chosen } as Schemas["ChangeSettings"],
        ...init,
      }),
    );
  };
  return (
    <Section
      title="When a new one is out"
      about="If it doesn't start properly, I go back to the one before. Nothing is lost."
    >
      <div className="opts">
        {MODES.map((each) => (
          <button
            key={each.id}
            type="button"
            className="opt"
            aria-pressed={each.id === mode}
            onClick={() => {
              choose(each.id);
            }}
          >
            <i />
            <span>
              {each.label}
              <br />
              <span className="small muted">{each.note}</span>
            </span>
          </button>
        ))}
      </div>
    </Section>
  );
}

function happened(entry: Entry): string {
  switch (entry.outcome) {
    case "updated":
      return "Installed";
    case "rolled_back":
      return `Didn't start properly, so I went back to ${entry.from_version ?? "the one before"}`;
    case "rollback_failed":
      return "Didn't start, and going back failed too. Run sudo jess status on your server";
    case "stopped":
      return "Stopped before anything changed";
    case "failed":
      return "Couldn't be installed. Nothing changed";
    case "skipped":
      return "You skipped it";
  }
}

function Past({ entry }: { entry: Entry }) {
  const format = useFormat();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Line
        main={<span className="num">{entry.version}</span>}
        note={happened(entry)}
        end={
          <>
            <span className="small muted num">{format.day(entry.at)}</span>
            {entry.notes && (
              <button
                type="button"
                className="btn sm"
                aria-expanded={open}
                onClick={() => {
                  setOpen(!open);
                }}
              >
                See what changed
              </button>
            )}
          </>
        }
      />
      {open && (
        <div className="pb-3">
          <ReleaseNotes text={entry.notes} />
        </div>
      )}
    </>
  );
}

export function UpdatesSettings() {
  const { data: updates } = useQuery(updatesQuery);
  if (!updates) return null;
  return (
    <div className="cols">
      <div className="page">
        <Version updates={updates} />
        <WhenOut mode={updates.mode} />
        <Section title="To install one at once">
          <Command>jess update</Command>
          <p className="muted">Run this on your server.</p>
        </Section>
      </div>
      <div className="page">
        <Section title="History">
          {updates.history.length ? (
            <Lines>
              {updates.history.map((entry) => (
                <Past key={`${entry.version}:${entry.at}`} entry={entry} />
              ))}
            </Lines>
          ) : (
            <p className="muted">Nothing installed here yet.</p>
          )}
        </Section>
      </div>
    </div>
  );
}
