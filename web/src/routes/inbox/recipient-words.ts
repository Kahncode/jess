// What sits beside an approval about its address (D133, daily-1-warnings.js): where it comes from when you know another
// one of theirs, else what to do before answering and what was checked. The names may be someone else's words: only
// ever text. What couldn't be checked says so.

import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { spokenDayAt } from "@/routes/inbox/time-words";

type Recipient = Schemas["RecipientBeside"];
type Row = [string, string];

export interface BesidePart {
  title: string;
  text?: string;
  rows?: Row[];
}

export const UNCHECKED = "Couldn't check";
export const CHECKED = "What I checked";

const counted = (count: number, one: string) => `${String(count)} ${one}${count === 1 ? "" : "s"}`;

/** "March" this year, "14/03/25" in another. */
function since(format: Formatter, at: string, now: Date): string {
  const day = format.dayKey(at);
  return day.slice(0, 4) === format.dayKey(now).slice(0, 4) ? format.month(day) : format.date(at);
}

/** How long ago a day given as YYYY-MM-DD was, in its largest whole unit: "11 years", "3 months", "12 days". */
function age(format: Formatter, from: string, now: Date): string {
  const today = format.dayKey(now);
  const [year = 0, month = 0, day = 0] = from.split("-").map(Number);
  const [thisYear = 0, thisMonth = 0, thisDay = 0] = today.split("-").map(Number);
  const months = (thisYear - year) * 12 + thisMonth - month - (thisDay < day ? 1 : 0);
  if (months >= 12) return counted(Math.floor(months / 12), "year");
  if (months >= 1) return counted(months, "month");
  const days = Math.round((Date.parse(today) - Date.parse(from)) / 86_400_000);
  return days >= 1 ? counted(days, "day") : "Less than a day";
}

function origin(format: Formatter, recipient: Recipient, now: Date): Row[] {
  const { claimed_by, first_email_at, usual_emails, usual_since } = recipient;
  const received = first_email_at && `An email received ${spokenDayAt(format, first_email_at)}`;
  const fresh = claimed_by ?? received;
  const from = usual_since ? ` since ${since(format, usual_since, now)}` : "";
  return [
    ...(fresh ? [["The new one", fresh] satisfies Row] : []),
    ...(usual_emails
      ? [["The usual one", `${counted(usual_emails, "email")}${from}`] satisfies Row]
      : []),
  ];
}

function askFirst({ person, company }: Recipient): string {
  if (person && company)
    return `Ask ${person} another way, by phone or through someone you know at ${company}.`;
  if (person) return `Ask ${person} another way, such as by phone.`;
  if (company) return `Ask someone you know at ${company} another way, such as by phone.`;
  return "Ask the person it's for another way, such as by phone.";
}

function fits(name: string, known: boolean | null): string {
  if (known === null) return UNCHECKED;
  return known ? `Fits ${name}` : `Doesn't fit ${name}`;
}

function checked(format: Formatter, recipient: Recipient, now: Date): Row[] {
  const { person, company, name_fits, company_fits, gets_mail, registered_on } = recipient;
  return [
    ...(person ? [["The name", fits(person, name_fits)] satisfies Row] : []),
    ...(company ? [["The company", fits(company, company_fits)] satisfies Row] : []),
    ["Gets mail", gets_mail === null ? UNCHECKED : gets_mail ? "Yes" : "No"],
    ["Age of the domain", registered_on ? age(format, registered_on, now) : UNCHECKED],
  ];
}

/** The parts beside the card, in order; none when there is nothing to say. */
export function recipientParts(
  format: Formatter,
  recipient: Recipient,
  now: Date = new Date(),
): BesidePart[] {
  if (recipient.has_usual) {
    const rows = origin(format, recipient, now);
    return rows.length ? [{ title: "Where the address comes from", rows }] : [];
  }
  return [
    ...(recipient.warned ? [{ title: "Before you answer", text: askFirst(recipient) }] : []),
    { title: CHECKED, rows: checked(format, recipient, now) },
  ];
}
