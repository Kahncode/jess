// The running stack, as scripts/e2e.py started it: its addresses, and commands in its containers, as on a server.

import { execFileSync } from "node:child_process";

function told(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name} isn't set: run the journeys with \`uv run scripts/e2e.py\``);
  return value;
}

export const ADDRESS = told("JESS_E2E_ADDRESS");
export const GOOGLE = told("JESS_E2E_GOOGLE");
export const MODELS = told("JESS_E2E_MODELS");
export const PUSH = told("JESS_E2E_PUSH");
const [DOCKER = "docker", ...COMPOSE] = JSON.parse(told("JESS_E2E_COMPOSE")) as string[];

/** Run a command in a service's container. Returns what it printed. */
function inContainer(service: string, command: string[], options: string[] = [], input = "") {
  return execFileSync(DOCKER, [...COMPOSE, "exec", "-T", ...options, service, ...command], {
    encoding: "utf8",
    input,
    timeout: 30_000,
  });
}

/** What `sudo jess setup-code` prints on a server. */
export function setupCode(): string {
  return inContainer("api", ["python", "-m", "jess", "setup-code"]).trim();
}

// Every row of the user, as the superuser: triggers and foreign keys off, as some tables only ever grow
const FORGET_THE_USER = `
DO $$
DECLARE name text;
BEGIN
  SET LOCAL session_replication_role = replica;
  FOR name IN
    SELECT table_name FROM information_schema.columns
    JOIN information_schema.tables USING (table_schema, table_name)
    WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND column_name = 'user_id'
  LOOP
    EXECUTE format('DELETE FROM %I', name);
  END LOOP;
  DELETE FROM users;
  DELETE FROM setup_codes;
END $$;
`;

/** As the superuser. `variables`: what psql puts in the statements, as `name=value`. */
function inDatabase(statements: string, ...variables: string[]): void {
  const set = ["ON_ERROR_STOP=1", ...variables].flatMap((each) => ["--set", each]);
  const psql = ["psql", "--dbname", "jess", "--quiet", ...set];
  inContainer("postgres", psql, ["--user", "postgres"], statements);
}

// The brain's pages, the scripts and the skills, which are files: those of the journey before would still be there
const FORGET_THE_FILES = `
import shutil
from jess.settings import get_settings
for folder in ("brain", "skills"):
    shutil.rmtree(get_settings().data.root / folder, ignore_errors=True)
`;

/** Jess as just installed: no user, no passkey, nothing of theirs. */
export function emptyJess(): void {
  inDatabase(FORGET_THE_USER);
  inContainer("api", ["python", "-c", FORGET_THE_FILES]);
  // How you write is a file: the next journey would find what this one saved
  const written = ["-ignore_readdir_race", "-path", "/srv/jess/data/writing/*", "-delete"];
  inContainer("api", ["find", "/srv/jess/data", ...written]);
}

// What Jess keeps of the emails and of what came of them. `mailboxes` stays: Jess read them all along, until just now
const AGE_THE_MAIL = `
BEGIN;
SET LOCAL session_replication_role = replica;
UPDATE emails SET at = at - :'by'::interval, created_at = created_at - :'by'::interval;
UPDATE sorted_emails SET sorted_at = sorted_at - :'by'::interval,
  reply_asked_at = reply_asked_at - :'by'::interval,
  archive_asked_at = archive_asked_at - :'by'::interval,
  label_asked_at = label_asked_at - :'by'::interval;
UPDATE contacts_made SET at = at - :'by'::interval WHERE channel = 'email';
UPDATE mail_drafts SET created_at = created_at - :'by'::interval;
UPDATE mail_follows SET created_at = created_at - :'by'::interval,
  labelled_at = labelled_at - :'by'::interval,
  settled_for = settled_for - :'by'::interval,
  snoozed_until = snoozed_until - :'by'::interval;
COMMIT;
`;

/** All that Jess keeps of the mail is this many days older. In hours, as Gmail's: a day may have 23. */
export function ageMail(days: number): void {
  inDatabase(AGE_THE_MAIL, `by=${String(days * 24)} hours`);
}

/** The words of every task seen so far stayed the same for an hour: what Jess waits for before it looks for work. */
export function settleTasks(): void {
  inDatabase("UPDATE work_looks SET seen_at = seen_at - interval '1 hour';");
}
