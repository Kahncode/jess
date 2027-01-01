// An MCP server that runs on Jess's own server, open in Connections (setup-connect-app.js, Found, with a warning; tech
// §5.2): what runs, all it reaches, its keys, its tools, and what it still needs from you first.

import { useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Field } from "@/components/field";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { useForSpace } from "@/routes/connect/data";
import { Section } from "@/routes/settings/section";
import { ServiceKeys } from "@/routes/settings/service-keys";
import { ServiceCopies, ServiceTools } from "@/routes/settings/service-tools";
import { hostsIn, nextStep, type Service, serviceHealth } from "@/routes/settings/services-data";
import { type ServiceWrites, useService } from "@/routes/settings/use-service";
import { useSay } from "@/shell/undo-context";

interface Part {
  service: Service;
  writes: ServiceWrites;
}

/** The one thing to do now. A key has its field, below. */
function NextStep({ service, writes }: Part) {
  const { offered, package: name } = service.local;
  const step = nextStep(service);
  const disabled = writes.busy !== null;
  if (step === "find")
    return (
      <Button
        action="show"
        variant="primary"
        disabled={disabled}
        onClick={() => void writes.find()}
      >
        Find its version
      </Button>
    );
  if (step === "accept" && offered)
    return (
      <Button
        action="confirm"
        variant="primary"
        disabled={disabled}
        onClick={() => void writes.accept(offered.digest)}
      >
        {`Use ${name} ${offered.version}`}
      </Button>
    );
  if (step === "key") return null;
  return (
    <Button
      action="run"
      variant={step ? "primary" : undefined}
      disabled={disabled}
      onClick={() => void writes.start()}
    >
      {step ? "Connect it" : "Test again"}
    </Button>
  );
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

function WhatRuns({ service, writes }: Part) {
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

function Remove({ service, writes, onRemoved }: Part & { onRemoved: () => void }) {
  const say = useSay();
  const [asking, setAsking] = useState(false);
  const close = () => {
    setAsking(false);
  };
  return (
    <div>
      <Button
        action="delete"
        variant="delete"
        onClick={() => {
          setAsking(true);
        }}
      >
        Remove
      </Button>
      <ConfirmDialog
        open={asking}
        title={`Remove ${service.name}?`}
        text="Its keys, the files it kept here and what you allowed go with it. Nothing brings them back."
        confirm="Remove"
        keep="Keep it"
        onClose={close}
        onConfirm={() => {
          close();
          void writes.remove().then((removed) => {
            if (!removed) return;
            say(`Removed ${service.name}`);
            onRemoved();
          });
        }}
      />
    </div>
  );
}

export function ServicePane({ service, onRemoved }: { service: Service; onRemoved: () => void }) {
  const writes = useService(service);
  const about = useForSpace(service.space_id);
  const part = { service, writes };
  return (
    <section aria-label={service.name}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>{service.name}</h2>
          <p className="muted">{`${serviceHealth(service).text}. ${about}`.trim()}</p>
        </div>
        <NextStep {...part} />
      </div>
      {writes.busy && <Working words={writes.busy} />}
      {writes.refused && <Warning>{writes.refused}</Warning>}
      {service.local.key_missed && (
        <Warning>
          It asked a site for something without its key in a header or in the address. That is the
          only way I can use a key for it, so part of it can&apos;t work here.
        </Warning>
      )}
      <div className="two">
        <div className="page">
          <WhatRuns {...part} />
          <ServiceKeys {...part} />
        </div>
        <div className="page">
          <ServiceTools {...part} />
          <ServiceCopies {...part} />
          <Remove {...part} onRemoved={onRemoved} />
        </div>
      </div>
    </section>
  );
}
