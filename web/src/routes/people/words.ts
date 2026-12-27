// When and where a person can be reached, in words (jess-brain-2-forms.js, plan-item-1-with.js).

import type { Schemas } from "@/api/client";
import { type Formatter, minutesAhead } from "@/lib/format";
import { openText, openTimesOf } from "@/routes/projects/when/opening";
import { capital } from "@/routes/rules/words";
import type { Address } from "./data";

type PersonHours = Schemas["PersonHours"];

/** "Lisbon time"; null when their clock shows the same time as yours. */
export function zoneText(zone: string, yours: string): string | null {
  if (!minutesAhead(yours, zone)) return null;
  return `${(zone.split("/").at(-1) ?? zone).replaceAll("_", " ")} time`;
}

/** "Mon to Thu, 09:00 to 17:00; Fri, 09:00 to 12:00". */
export function hoursText(format: Formatter, { hours }: Pick<PersonHours, "hours">): string {
  const usual = openTimesOf(hours).flatMap((each) => openText(format, each) ?? []);
  return capital(usual.join("; ")) || "Only on some dates";
}

/** Their hours, with the time zone when it isn't yours; whoever has none can be reached any time. */
export function reachText(format: Formatter, hours: PersonHours | null, yours: string): string {
  if (!hours) return "Any time";
  const zone = zoneText(hours.time_zone, yours);
  return [hoursText(format, hours), zone].filter(Boolean).join(", ");
}

// An email address or a number says by itself what it is
const CHANNELS: Partial<Record<Address["channel"], string>> = {
  slack: "Slack",
  whatsapp: "WhatsApp",
  linkedin: "LinkedIn",
};

/** Where an address is, and how it is known: "You confirmed it", "An email from Marta says so". */
export function addressNote({ channel, claimed_by: source, by_mail: byMail }: Address): string {
  const how = source
    ? `${capital(source)} says so`
    : byMail
      ? "You wrote to it"
      : "You confirmed it";
  const where = CHANNELS[channel];
  return where ? `${where}. ${how}` : how;
}
