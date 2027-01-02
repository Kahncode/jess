// Refused by the organization (setup-0-google.js, Google blocked): what to send your admin, copied in one tap.

import { Command } from "@/components/command";
import { Warning } from "@/components/surfaces";
import type { Connection } from "@/routes/connect/data";
import { Section } from "@/routes/settings/section";

/** What it does with files, as Google's rules see it: no permission is for a folder. */
const IN_DRIVE: Record<Connection["drive"]["sees"], string> = {
  made: "",
  meet: ", reads notes from Google Meet",
  folders: ", reads Drive",
  all: ", reads Drive",
};

function whatItDoes({ mail, drive }: Connection): string {
  const { on, send, organize, auto_reply } = mail.choice;
  const does = [
    on
      ? "It reads calendars, mail and contacts, writes email drafts"
      : "It reads calendars and contacts",
    on && send && ", sends email",
    on && organize && ", labels and archives email",
    on && auto_reply && ", turns automatic replies on and off",
    ", keeps the files it makes in Drive",
    IN_DRIVE[drive.sees],
    drive.write && ", files things there",
    ", and writes to its own calendar and events it created.",
  ];
  return does.filter(Boolean).join("");
}

function messageFor(account: Connection): string {
  const app =
    account.client_id ?? "The app I made for my assistant, in our organization's Google Cloud";
  return `Please allow this app under Security, API controls, App access control:\n\n${app}\n\n${whatItDoes(account)}`;
}

export function Blocked({ connection, refused }: { connection: Connection; refused: string }) {
  return (
    <>
      {refused && <Warning>{refused}</Warning>}
      <Section
        title="Your organization doesn't allow it yet"
        about="Google refused the sign-in because of a rule your admin set. Send them this, then try again."
      >
        <Command wrap>{messageFor(connection)}</Command>
      </Section>
    </>
  );
}
