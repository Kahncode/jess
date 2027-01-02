// What runs of a service that is on Jess's own server (setup-connect-app.js, Found, with a warning; tech §5.2): its package,
// its version, which changes with your yes alone, and all it reaches.

import { useState } from "react";

import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Section } from "@/routes/settings/section";
import { hostsIn, type LocalService } from "@/routes/settings/services-data";
import type { ServiceWrites } from "@/routes/settings/use-service";

interface Part {
  service: LocalService;
  writes: ServiceWrites;
}

function Hosts({ service, writes }: Part) {
  const { hosts } = service.local;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  if (!editing)
    return (
      <div>
        <Button
          action="edit"
          small
          onClick={() => {
            setText(hosts.join(", "));
            setEditing(true);
          }}
        >
          Change what it reaches
        </Button>
      </div>
    );
  return (
    <form
      className="grid gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        void writes.setHosts(hostsIn(text)).then((saved) => {
          if (saved) setEditing(false);
        });
      }}
    >
      <Field
        label="Reaches only"
        hint="The names of its sites, with a comma between. Its keys can go to each of them."
        value={text}
        autoCapitalize="none"
        spellCheck={false}
        autoFocus
        onChange={(event) => {
          setText(event.target.value);
        }}
      />
      <div className="flex flex-wrap gap-2">
        <Button action="confirm" variant="primary" type="submit" disabled={writes.busy !== null}>
          Save
        </Button>
        <Button
          action="close"
          onClick={() => {
            setEditing(false);
          }}
        >
          Leave it
        </Button>
      </div>
    </form>
  );
}

export function WhatRuns({ service, writes }: Part) {
  const { ecosystem, hosts, offered, package: name, version } = service.local;
  const facts: [string, string][] = [
    ["Package", [name, version ?? offered?.version].filter(Boolean).join(" ")],
    ["Found on", ecosystem === "python" ? "pypi.org" : "npmjs.com"],
    ["Runs", "On your server, apart from everything else"],
    ["Reaches only", hosts.join(", ") || "Nothing"],
  ];
  return (
    <Section title="What runs">
      <dl className="facts">
        {facts.map(([term, value]) => (
          <div className="contents" key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <Hosts service={service} writes={writes} />
      {version && <NewVersion service={service} writes={writes} />}
    </Section>
  );
}

/** The version in use stays until you say yes to another. */
function NewVersion({ service, writes }: Part) {
  const { offered, package: name, version } = service.local;
  const [newest, setNewest] = useState(false);
  if (!offered)
    return (
      <div className="flex flex-wrap items-center gap-2">
        <Button
          action="show"
          small
          disabled={writes.busy !== null}
          onClick={() => void writes.find().then(setNewest)}
        >
          Look for a newer version
        </Button>
        {newest && (
          <span className="small muted">{`${version ?? ""} is the newest I may use`}</span>
        )}
      </div>
    );
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        action="confirm"
        variant="primary"
        small
        disabled={writes.busy !== null}
        onClick={() => void writes.accept(offered.digest)}
      >
        {offered.version === version
          ? `Use ${name} with its newer parts`
          : `Use ${name} ${offered.version}`}
      </Button>
      <span className="small muted">{`${version ?? ""} runs until you do`}</span>
    </div>
  );
}
