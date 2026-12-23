// The backup bucket's guides (setup-backups.js), one per provider, and one for any other S3 provider, without links.
// Backups know no provider (D65): only these words do. Each address is one the provider's documentation gives.

import type { Schemas } from "@/api/client";
import type { Guide, GuideTest, NotTested, Sentence } from "@/guides/guide";

export type BucketField = "address" | "name" | "keyId" | "key" | "limit";
type Check = keyof Schemas["BucketTest"];
type Problem = Exclude<Schemas["BucketProblem"], NotTested>;
export type BucketGuide = Guide<BucketField, Check, Problem> & { test: GuideTest<Check, Problem> };

const TEST: GuideTest<Check, Problem> = {
  button: "Test the bucket",
  checks: {
    write_read: { text: "I can write and read it" },
    lock: { text: "Deleting is refused", note: "It is locked" },
    expiry: { text: "Nothing deletes old backups", note: "No expiry rule" },
  },
  problems: {
    no_answer: {
      text: "The bucket doesn't answer",
      note: "Check the address of step 3, then test again.",
      step: 3,
    },
    wrong_key: {
      text: "The key is refused",
      note: "Check the key ID and the key secret of step 3, then test again.",
      step: 3,
    },
    no_bucket: {
      text: "There is no such bucket",
      note: "Check the bucket's name and address of step 3, then test again.",
      step: 3,
    },
    cannot_write: {
      text: "I can't write in it",
      note: "Make a key that may read and write there, as in step 2, then test again.",
      step: 2,
    },
    cannot_read: {
      text: "I can't read what I wrote",
      note: "Make a key that may read and write there, as in step 2, then test again.",
      step: 2,
    },
    not_locked: {
      text: "Deleting worked",
      note: "So the bucket is not locked. Add the lock rule of step 1, then test again.",
      step: 1,
    },
    lock_unknown: {
      text: "I can't tell if it is locked",
      note: "Check the lock rule of step 1, then test again.",
      step: 1,
    },
    expires: {
      text: "A rule deletes old backups",
      note: "Remove the rule that deletes old files, as in step 1, then test again.",
      step: 1,
    },
    expiry_unknown: {
      text: "I can't tell if a rule deletes old backups",
      note: "This key can't read the bucket's rules. Make one that can, in step 2, then test again.",
      step: 2,
    },
  },
};

const FIELDS = [
  { id: "address", label: "Address", placeholder: "storage.example.com" },
  { id: "name", label: "Bucket" },
  { id: "keyId", label: "Key ID" },
  { id: "key", label: "Key secret", secret: true },
  {
    id: "limit",
    label: "Warn me at",
    pattern: {
      source: "\\s*[1-9][0-9]{0,5}\\s*([Gg][Bb])?\\s*",
      words: "A size in GB, such as 5 GB",
    },
  },
] as const;

const NO_EXPIRY = "Leave out any rule that deletes old files.";

function guide(id: string, name: string, bucket: Sentence, key: Sentence): BucketGuide {
  return {
    id: `bucket-${id}`,
    name,
    steps: [
      { title: "Make a private bucket", line: bucket },
      { title: "Make a key for this bucket only", line: key },
      { title: "Bring them here", fields: FIELDS },
    ],
    test: TEST,
  };
}

const R2 = "https://dash.cloudflare.com/?to=/:account/r2/overview";
// The one address of its console in its documentation: each page is in the menu from there
const B2 = "https://secure.backblaze.com/user_signin.htm";

export const BUCKET_GUIDES: readonly BucketGuide[] = [
  guide(
    "r2",
    "Cloudflare R2",
    [
      "Make it in ",
      { text: "Cloudflare, R2", href: R2 },
      `. Add a lock rule of 30 days, so nobody can delete a recent backup. ${NO_EXPIRY}`,
    ],
    [
      "Make it in ",
      { text: "Cloudflare, R2 API tokens", href: R2 },
      ". It may read and write there, and nowhere else.",
    ],
  ),
  guide(
    "b2",
    "Backblaze B2",
    [
      "Make it in ",
      { text: "Backblaze, Buckets", href: B2 },
      `. Turn on Object Lock, with a default retention of 30 days in compliance mode, so nobody can delete a recent backup. ${NO_EXPIRY}`,
    ],
    [
      "Make it in ",
      { text: "Backblaze, Application Keys", href: B2 },
      ". It may read and write there, read the bucket's lifecycle rules, and nothing elsewhere.",
    ],
  ),
  guide(
    "other",
    "Another",
    [
      `Make it at any provider with an S3 address. Lock its files for 30 days, so nobody can delete a recent backup. ${NO_EXPIRY}`,
    ],
    ["It may read and write there, read the bucket's lifecycle rules, and nothing elsewhere."],
  ),
];
