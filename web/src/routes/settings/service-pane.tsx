// A service open in Connections (setup-connect-app.js, Pick its tools; tech §5.2, §5.8), on the web, on Jess's own server or
// an API: what it is, its sign-in or its keys, what it still needs from you first, and its tools with a test.

import { useState } from "react";

import { Button } from "@/components/button";
import { ConfirmDialog } from "@/components/confirm";
import { Working } from "@/components/progress";
import { Dot, Line, Lines, Warning } from "@/components/surfaces";
import { useForSpace } from "@/routes/connect/data";
import { WhoWrites } from "@/routes/settings/found-choices";
import { Section } from "@/routes/settings/section";
import { ApiOffer } from "@/routes/settings/service-api";
import { ServiceKeys } from "@/routes/settings/service-keys";
import { WhatRuns } from "@/routes/settings/service-local";
import { MayDo, MayRead, ServiceCopies } from "@/routes/settings/service-tools";
import { AppCodes, WhereItIs } from "@/routes/settings/service-web";
import {
  isApi,
  isLocal,
  nextStep,
  type Service,
  serviceHealth,
  signInRefusal,
} from "@/routes/settings/services-data";
import { type ServiceWrites, useService } from "@/routes/settings/use-service";
import { useSay } from "@/shell/undo-context";

interface Part {
  service: Service;
  writes: ServiceWrites;
}

/** The one thing to do now, and how. null: a field below asks for it, or it is under way. */
function stepOf({ service, writes }: Part) {
  const { local, name } = service;
  switch (nextStep(service)) {
    case "find":
      return { action: "show", label: "Find its version", go: writes.find } as const;
    case "accept": {
      const offered = local?.offered;
      if (!offered) return null;
      const label = `Use ${local.package} ${offered.version}`;
      return { action: "confirm", label, go: () => writes.accept(offered.digest) } as const;
    }
    case "read":
      return { action: "run", label: "Read it again", go: writes.readApi } as const;
    case "sign-in":
      return { action: "connect", label: `Sign in at ${name}`, go: writes.signIn } as const;
    case "try":
      return { action: "run", label: "Connect it", go: writes.start } as const;
    case null:
      return { action: "run", label: "Test again", go: writes.start, done: true } as const;
    default:
      return null;
  }
}

function NextStep(part: Part) {
  const step = stepOf(part);
  if (!step) return null;
  return (
    <Button
      action={step.action}
      variant={"done" in step ? undefined : "primary"}
      disabled={part.writes.busy !== null}
      onClick={() => void step.go()}
    >
      {step.label}
    </Button>
  );
}

/** Its test: it told me its tools. */
function ItWorks({ service }: { service: Service }) {
  const { status } = serviceHealth(service);
  if (nextStep(service) !== null || (status !== "done" && status !== "soon")) return null;
  const count = service.tools.filter(({ state }) => state !== "gone").length;
  return (
    <Section title="It works">
      <Lines>
        <Line
          main={
            <span className="inline-flex items-center gap-2">
              <Dot status="done" />
              It answered me
            </span>
          }
          note={count === 1 ? "It has 1 tool" : `It has ${String(count)} tools`}
        />
      </Lines>
    </Section>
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

function WhatItIs(part: Part) {
  const { service, writes } = part;
  if (isLocal(service)) return <WhatRuns service={service} writes={writes} />;
  return (
    <>
      <WhereItIs service={service} />
      {isApi(service) && <ApiOffer service={service} writes={writes} />}
      {nextStep(service) === "codes" && <AppCodes service={service} writes={writes} />}
    </>
  );
}

/** What went wrong, or what to look at. `back`: why the sign-in that just came back failed. */
function Warnings({ service, writes, back }: Part & { back: string | undefined }) {
  return (
    <>
      {writes.busy && <Working words={writes.busy} />}
      {back && !writes.busy && !writes.refused && <Warning>{signInRefusal(back)}</Warning>}
      {writes.refused && <Warning>{writes.refused}</Warning>}
      {service.api?.state === "failed" && service.api.problem && (
        <Warning>{service.api.problem}</Warning>
      )}
      {service.local?.key_missed && (
        <Warning>
          It asked a site for something without its key in a header or in the address. That is the
          only way I can use a key for it, so part of it can&apos;t work here.
        </Warning>
      )}
    </>
  );
}

export function ServicePane({
  service,
  back,
  justNow = false,
  onDone,
}: {
  service: Service;
  /** Why its sign-in, just back, failed. */
  back?: string | undefined;
  /** Its sign-in just came back, and worked. */
  justNow?: boolean;
  /** Nothing is left to do here, or it is removed. */
  onDone: () => void;
}) {
  const writes = useService(service);
  const about = useForSpace(service.space_id);
  const part = { service, writes };
  const works = nextStep(service) === null;
  const said =
    justNow && works ? `${about} Connected just now.` : `${serviceHealth(service).text}. ${about}`;
  // What is left to do comes first; once it works, its tools do
  const itself = (
    <>
      <WhatItIs {...part} />
      <ServiceKeys {...part} />
    </>
  );
  return (
    <section aria-label={service.name}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>{service.name}</h2>
          <p className="muted">{said.trim()}</p>
        </div>
        <NextStep {...part} />
      </div>
      <Warnings {...part} back={back} />
      <div className="two">
        <div className="page">
          <ItWorks service={service} />
          {!works && itself}
          <MayRead {...part} />
        </div>
        <div className="page">
          <MayDo {...part} />
          {works && itself}
          <ServiceCopies {...part} />
          <WhoWrites
            onlyYou={service.only_you_write}
            onChange={(only_you_write) => void writes.change({ only_you_write })}
          />
          <div className="flex flex-wrap items-center gap-2">
            {justNow && works && (
              <Button action="confirm" variant="primary" onClick={onDone}>
                Done
              </Button>
            )}
            <Remove {...part} onRemoved={onDone} />
          </div>
        </div>
      </div>
    </section>
  );
}
