// The recovery kit in Settings, Backups (setup-backups.js): its version, whether it is saved, the command that shows it on
// the server, and its check code until it is saved.

import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/button";
import { Command } from "@/components/command";
import { Field } from "@/components/field";
import { Warning } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { type Kit, KIT_COMMAND, kitQuery, useCodeForm } from "@/routes/settings/recovery-kit";
import { Section } from "@/routes/settings/section";
import { useFormat } from "@/shell/format";

/** "Version 3, from Sat 12/12. You checked its code the same day." */
function savedText(kit: Kit, savedAt: string, format: Formatter): string {
  const sameDay = format.dayKey(kit.made_at) === format.dayKey(savedAt);
  return `. You checked its code ${sameDay ? "the same day" : `on ${format.shortDay(savedAt)}`}.`;
}

function CheckForm() {
  const { submit, field, refused, busy } = useCodeForm();
  return (
    <form className="grid gap-3" onSubmit={submit}>
      <Field label="Check code, from the last line" {...field} />
      {refused && <Warning>{refused}</Warning>}
      <div>
        <Button
          type="submit"
          variant="primary"
          action="confirm"
          aria-disabled={busy ? true : undefined}
        >
          Check the code
        </Button>
      </div>
    </form>
  );
}

export function KitSection() {
  const format = useFormat();
  const { data: kit } = useQuery(kitQuery);
  if (kit === undefined) return null;
  return (
    <Section title="Recovery kit">
      {kit === null ? (
        <Warning>
          My vault doesn&apos;t answer, so I can&apos;t tell which version is current.
        </Warning>
      ) : (
        <p>
          Version <span className="num">{kit.version}</span>, from {format.shortDay(kit.made_at)}
          {kit.saved_at ? savedText(kit, kit.saved_at, format) : ". It isn't saved yet."}
        </p>
      )}
      <Command>{KIT_COMMAND}</Command>
      <p className="muted">
        {kit && !kit.saved_at
          ? "Run this on your server and keep the kit in your password manager. "
          : "Run this on your server to see it again. "}
        It never comes through this app: it holds the key to your vault.
      </p>
      {kit && !kit.saved_at && <CheckForm />}
    </Section>
  );
}

/** Once the bucket is saved: the kit holds it, so its new version is to be saved. */
export function NewKitSection() {
  const { data: kit } = useQuery(kitQuery);
  if (!kit) return null;
  return (
    <Section title="Then save your new kit">
      {kit.saved_at ? (
        <p>
          Kit version <span className="num">{kit.version}</span> is saved.
        </p>
      ) : (
        <>
          <Command>{KIT_COMMAND}</Command>
          <p className="muted">
            It now holds the bucket key too. Run this on your server and keep it in your password
            manager.
          </p>
          <CheckForm />
        </>
      )}
    </Section>
  );
}
