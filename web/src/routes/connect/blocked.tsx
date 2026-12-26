// Refused by the organization (setup-0-google.js, Google blocked): what to send your admin, copied in one tap.

import { Command } from "@/components/command";
import { Warning } from "@/components/surfaces";
import type { Connection } from "@/routes/connect/data";
import { Section } from "@/routes/settings/section";

function whatItDoes({ on, send, organize }: Connection["mail"]["choice"]): string {
  if (!on)
    return "It reads calendars and contacts, and writes to its own calendar and events it created.";
  const more = [send && ", sends email", organize && ", labels and archives email"];
  return `It reads calendars, mail and contacts, writes email drafts${more.filter(Boolean).join("")}, and writes to its own calendar and events it created.`;
}

function messageFor({ client_id, mail }: Connection): string {
  const app = client_id ?? "The app I made for my assistant, in our organization's Google Cloud";
  return `Please allow this app under Security, API controls, App access control:\n\n${app}\n\n${whatItDoes(mail.choice)}`;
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
