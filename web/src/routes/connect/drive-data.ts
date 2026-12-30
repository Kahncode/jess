// What Jess sees in an account's Drive (features §18b, D184): your choice in words, what it needs at Google, and the id of
// a folder from its address.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Connection } from "@/routes/connect/data";

export type DriveChoice = Schemas["DriveChoice"];
export type DriveSees = Schemas["DriveSees"];

/** The names of the folders you picked, read at Google each time, and what stops Drive. */
export const driveQuery = ({ id, drive, missing }: Connection) => ({
  queryKey: ["connection-drive", id, drive, missing],
  queryFn: async () =>
    dataOf(
      await api.GET("/api/connections/{connection_id}/drive", {
        params: { path: { connection_id: id } },
      }),
    ),
  retry: false,
});

/** Google has one permission for all of Drive, and none for a folder. */
export const isWide = (sees: DriveSees) => sees === "folders" || sees === "all";

/** The choice with another one of what I see: filing things needs folders, or all of it. */
export const seeing = (choice: DriveChoice, sees: DriveSees): DriveChoice => ({
  ...choice,
  sees,
  write: choice.write && isWide(sees),
});

/** Google hasn't allowed all of the choice. */
export const lacksDrive = ({ missing }: Connection) =>
  missing.some((permission) => permission.startsWith("drive_"));

// Each has the one before in it
const REACH = ["drive_files", "drive_meet", "drive_read", "drive_write"] as const;

/** An earlier sign-in lets Jess do more in Drive than you chose since. */
export function allowsMore({ granted, drive: { sees, write } }: Connection): boolean {
  const needed = isWide(sees) ? (write ? 3 : 2) : sees === "meet" ? 1 : 0;
  return REACH.slice(needed + 1).some((permission) => granted.includes(permission));
}

/** "Files I make, and 2 folders". */
export function driveSaid({ sees, write, folders }: DriveChoice): string {
  const filing = write ? ", to file things too" : "";
  if (sees === "all") return `All of it${filing}`;
  if (sees === "meet") return "Files I make, and notes from Google Meet";
  if (sees === "made") return "Files I make";
  const count = folders.length;
  const picked = count ? `${String(count)} folder${count === 1 ? "" : "s"}` : "no folder yet";
  return `Files I make, and ${picked}${filing}`;
}

/** What Google was asked for, which is wider than folders. */
export function driveAsked({ sees, write }: DriveChoice): string[] {
  const asked = ["use the files I make"];
  if (sees === "meet") asked.push("read notes from Google Meet");
  if (isWide(sees)) asked.push(write ? "read and change all of Drive" : "read all of Drive");
  return asked;
}

const ID = /^[A-Za-z0-9_-]{10,200}$/;
const FOLDER = /^\/drive\/(?:u\/\d+\/)?(?:mobile\/)?folders\/([^/]+)\/?$/;

/** The id of the folder at this address in Drive, or typed as it is; null for anything else, such as a file's link. */
export function folderIdOf(typed: string): string | null {
  const text = typed.trim();
  if (ID.test(text)) return text;
  const address = /^https?:\/\//i.test(text) ? text : `https://${text}`;
  if (!URL.canParse(address)) return null;
  const { hostname, pathname } = new URL(address);
  const id = hostname === "drive.google.com" ? FOLDER.exec(pathname)?.[1] : undefined;
  return id !== undefined && ID.test(id) ? id : null;
}
