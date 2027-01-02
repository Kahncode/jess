// What Jess may do in a mailbox (D141), as the guide and a connected account share it: its parts, and what each needs at
// Google.

import type { Schemas } from "@/api/client";
import type { Connection } from "@/routes/connect/data";

export type MailChoice = Schemas["MailChoice"];
/** `on` is reading, Jess's labels and drafts, which come together. */
export type MailPart = keyof MailChoice;

const NEEDS: Record<MailPart, readonly Schemas["Permission"][]> = {
  on: ["mail_read", "mail_labels", "mail_drafts"],
  send: ["mail_send"],
  organize: ["mail_organize"],
  auto_reply: ["mail_auto_reply"],
};
export const MAIL_PARTS = Object.keys(NEEDS) as MailPart[];

/**
 * The choice with one part turned on or off. Without mail, nothing else is on; with it, sending and filing wait for you.
 */
export function withPart(choice: MailChoice, part: MailPart, on: boolean): MailChoice {
  return part === "on"
    ? { on, send: false, organize: false, auto_reply: on }
    : { ...choice, [part]: on };
}

/** Google hasn't allowed what this part needs. */
export const lacks = ({ missing }: Connection, part: MailPart) =>
  NEEDS[part].some((permission) => missing.includes(permission));

/** Mail is off in it, or on and not allowed at Google yet. */
export const isWithoutMail = (account: Connection) =>
  !account.mail.choice.on || lacks(account, "on");
