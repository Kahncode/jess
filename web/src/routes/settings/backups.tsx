// Settings, Backups (setup-backups.js): for now, the recovery kit: its version, whether it is saved, and the command that
// shows it on the server.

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

/** Its Recovery kit section. */
function KitSection() {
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

export function BackupsSettings() {
  return (
    <div className="page">
      <KitSection />
    </div>
  );
}
