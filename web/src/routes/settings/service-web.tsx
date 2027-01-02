// Where a service on the web is, and the two codes of an app of yours there, when it signs in no other way (tech §5.2).

import { type SubmitEvent, useRef } from "react";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { CodeInput } from "@/components/field";
import { bare } from "@/routes/settings/found-data";
import { SIGN_IN } from "@/routes/settings/found-words";
import { Section } from "@/routes/settings/section";
import type { Service } from "@/routes/settings/services-data";
import type { ServiceWrites } from "@/routes/settings/use-service";

// Where each service sends you back after its sign-in (jess/api/oauth.py)
const RETURN = "/oauth/callback";

export function WhereItIs({ service }: { service: Service }) {
  const address = service.address ?? service.api?.address;
  const facts: [string, string][] = [
    ...(address
      ? [[service.api ? "Described at" : "Address", bare(address)] as [string, string]]
      : []),
    ...(service.api?.hosts.length
      ? [["Reaches only", service.api.hosts.join(", ")] as [string, string]]
      : []),
    ...(service.api ? [] : [["Sign-in", SIGN_IN[service.way]] as [string, string]]),
  ];
  return (
    <Section title="Where it is">
      <dl className="facts">
        {facts.map(([term, value]) => (
          <div className="contents" key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

/** The client ID and secret, read from their fields when sent, and in no state. */
export function AppCodes({ service, writes }: { service: Service; writes: ServiceWrites }) {
  const id = useRef<HTMLInputElement>(null);
  const secret = useRef<HTMLInputElement>(null);
  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const client_id = id.current?.value.trim();
    if (!client_id || !secret.current || writes.busy) return;
    const client_secret = secret.current.value.trim() || null;
    secret.current.value = "";
    void writes.saveCodes({ client_id, client_secret });
  };
  return (
    <Section
      title={`An app of yours at ${service.name}`}
      about="It lets in only apps it knows. Make one in its settings, with this address to come back to."
    >
      <Command>{`${location.origin}${RETURN}`}</Command>
      <form className="grid gap-3" onSubmit={submit}>
        <CodeInput label="Client ID" ref={id} />
        <CodeInput
          label="Client secret"
          ref={secret}
          secret
          hint="Goes straight to your vault. Leave it empty if there is none."
        />
        <div>
          <Button action="connect" variant="primary" type="submit" disabled={writes.busy !== null}>
            {`Sign in at ${service.name}`}
          </Button>
        </div>
      </form>
    </Section>
  );
}
