// Refused by the organization (setup-0-google.js, Google blocked): what to send your admin, copied in one tap.

import { Command } from "@/components/command";
import { Warning } from "@/components/surfaces";
import { Section } from "@/routes/settings/section";

function messageFor(clientId: string | null): string {
  const app = clientId ?? "The app I made for my assistant, in our organization's Google Cloud";
  return `Please allow this app under Security, API controls, App access control:\n\n${app}\n\nIt reads calendars and contacts, and writes to its own calendar and events it created.`;
}

export function Blocked({ clientId, refused }: { clientId: string | null; refused: string }) {
  return (
    <>
      {refused && <Warning>{refused}</Warning>}
      <Section
        title="Your organization doesn't allow it yet"
        about="Google refused the sign-in because of a rule your admin set. Send them this, then try again."
      >
        <Command wrap>{messageFor(clientId)}</Command>
      </Section>
    </>
  );
}
