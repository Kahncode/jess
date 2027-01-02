// The keys of a service: one field for each, never what is in it.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { SecretField, SecretInput } from "@/components/field";
import { secretsQuery } from "@/routes/settings/connections-data";
import { Section } from "@/routes/settings/section";
import { keysOf, nextStep, type Service } from "@/routes/settings/services-data";
import type { ServiceWrites } from "@/routes/settings/use-service";
import { useFormat } from "@/shell/format";

/** Where a key goes from its field. */
export const KEY_HINT = "Goes straight to your vault, then to this service alone.";
const HINT_HERE = "Goes straight to your vault. Its program gets a stand-in, never the key.";

export function ServiceKeys({ service, writes }: { service: Service; writes: ServiceWrites }) {
  const format = useFormat();
  const { data: secrets = [] } = useQuery(secretsQuery);
  const [replacing, setReplacing] = useState<string | null>(null);
  const keys = keysOf(service);
  if (!keys.length) return null;
  const close = () => {
    setReplacing(null);
  };
  const first = keys.find(({ secretId }) => !secretId)?.label;
  return (
    <Section title={keys.length > 1 ? "Its keys" : "Its key"}>
      {keys.map((key) => {
        const { label, secretId } = key;
        const saved = secrets.find(({ id }) => id === secretId);
        if (saved && replacing !== label)
          return (
            <SecretField
              key={label}
              label={label}
              saved={format.date(saved.saved_at)}
              onReplace={() => {
                setReplacing(label);
              }}
            />
          );
        // One at a time: each takes the focus
        if (replacing !== label && label !== first) return null;
        return (
          <SecretInput
            key={label}
            label={label}
            hint={service.local ? HINT_HERE : KEY_HINT}
            onClose={close}
            onSave={async (value) => {
              if (await writes.saveKey(key, value)) close();
            }}
          />
        );
      })}
      {service.local && nextStep(service) === "key" && (
        <p className="small muted">It starts once it has {keys.length > 1 ? "them" : "it"}.</p>
      )}
    </Section>
  );
}
