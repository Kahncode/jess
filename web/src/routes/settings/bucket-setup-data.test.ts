import { expect, it } from "vitest";

import { readAddress } from "@/routes/settings/bucket-setup-data";

const HOST = "account.r2.example.com";

it.each([
  [HOST, HOST, null],
  [`https://${HOST}/`, HOST, null],
  [` HTTPS://${HOST}/jess-backups `, HOST, "jess-backups"],
  [`${HOST}:9000/jess.backups/`, `${HOST}:9000`, "jess.backups"],
])("reads the address %s", (typed, host, name) => {
  expect(readAddress(typed)).toEqual({ host, name });
});

it.each([
  "",
  "https://",
  `http://${HOST}`,
  `http://${HOST}/jess-backups`,
  `https://${HOST}/jess-backups/daily`,
  `https://${HOST}/jess-backups?region=auto`,
  `https://user@${HOST}/jess-backups`,
])("refuses the address %s", (typed) => {
  expect(readAddress(typed)).toBeNull();
});
