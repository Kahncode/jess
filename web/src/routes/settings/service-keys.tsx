// The keys of an MCP server that runs on Jess's own server: one field for each, never what is in it.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { SecretField, SecretInput } from "@/components/field";
import { secretsQuery } from "@/routes/settings/connections-data";
import { Section } from "@/routes/settings/section";
import { nextStep, type Service } from "@/routes/settings/services-data";
import type { ServiceWrites } from "@/routes/settings/use-service";
import { useFormat } from "@/shell/format";

const HINT = "Goes straight to your vault. Its program gets a stand-in, never the key.";

export function ServiceKeys({ service, writes }: { service: Service; writes: ServiceWrites }) {
  const format = useFormat();
  const { data: secrets = [] } = useQuery(secretsQuery);
  const [replacing, setReplacing] = useState<string | null>(null);
  const { keys } = service.local;
  if (!keys.length) return null;
  const close = () => {
    setReplacing(null);
  };
  const first = keys.find(({ secret_id }) => !secret_id)?.name;
  return (
    <Section title={keys.length > 1 ? "Its keys" : "Its key"}>
      {keys.map(({ name, secret_id }) => {
        const saved = secrets.find(({ id }) => id === secret_id);
        if (saved && replacing !== name)
          return (
            <SecretField
              key={name}
              label={name}
              saved={format.date(saved.saved_at)}
              onReplace={() => {
                setReplacing(name);
              }}
            />
          );
        // One at a time: each takes the focus
        if (replacing !== name && name !== first) return null;
        return (
          <SecretInput
            key={name}
            label={name}
            hint={HINT}
            onClose={close}
            onSave={async (value) => {
              if (await writes.saveKey(name, value)) close();
            }}
          />
        );
      })}
      {nextStep(service) === "key" && (
        <p className="small muted">It starts once it has {keys.length > 1 ? "them" : "it"}.</p>
      )}
    </Section>
  );
}
