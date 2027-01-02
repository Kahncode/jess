// What Jess may do in an account's mailbox (setup-0-google-mail.js, D141): use mail or not, then send, label and archive,
// and turn on automatic replies, each on its own. In the guide before the first sign-in, and on a connected account (account-mail.tsx).

import type { ReactNode } from "react";

import { Line, Lines } from "@/components/surfaces";
import { Switch } from "@/components/switch";
import { type MailChoice, type MailPart, withPart } from "@/routes/connect/mail-data";
import { Section } from "@/routes/settings/section";

const PARTS: Record<MailPart, { name: string; note: string }> = {
  on: { name: "Use mail in this account", note: "Off, I only use calendars and contacts" },
  send: { name: "Send", note: "Asks before every send, unless you allow someone by name" },
  organize: { name: "Label and archive", note: "Asks first, until you say I needn't" },
  auto_reply: {
    name: "Turn on automatic replies",
    note: "For your time off. Shows you the text first",
  },
};

export function MailSection({
  choice,
  about,
  notes = {},
  onChange,
  children,
}: {
  choice: MailChoice;
  about?: string | undefined;
  /** In place of a part's usual line, such as when Google hasn't allowed it. `on` is reading and drafts. */
  notes?: Partial<Record<MailPart, string>>;
  onChange: (choice: MailChoice, part: MailPart) => void;
  children?: ReactNode;
}) {
  const part = (id: MailPart, note = PARTS[id].note) => (
    <Line
      main={PARTS[id].name}
      note={note}
      end={
        <Switch
          label={PARTS[id].name}
          on={choice[id]}
          onChange={(on) => {
            onChange(withPart(choice, id, on), id);
          }}
        />
      }
    />
  );
  return (
    <Section title="Mail" about={about}>
      <Lines>
        {part("on")}
        {choice.on && (
          <>
            <Line
              main="Read it and write drafts"
              note={notes.on ?? "All of it but Spam and Trash. I never delete an email"}
              end={<span className="small muted">With mail, always</span>}
            />
            {part("send", notes.send)}
            {part("organize", notes.organize)}
            {part("auto_reply", notes.auto_reply)}
          </>
        )}
      </Lines>
      {children}
    </Section>
  );
}
