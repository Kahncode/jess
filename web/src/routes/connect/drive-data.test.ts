import { expect, it } from "vitest";

import { folderIdOf } from "@/routes/connect/drive-data";

const ID = "1AbC_invented-Folder";

it.each([
  [`https://drive.google.com/drive/folders/${ID}`, ID],
  [`https://drive.google.com/drive/u/0/folders/${ID}?resourcekey=0-x&usp=sharing`, ID],
  [`  drive.google.com/drive/mobile/folders/${ID}/#top `, ID],
  [ID, ID],
  [`https://drive.google.com/file/d/${ID}/view`, null],
  ["https://drive.google.com/drive/my-drive", null],
  [`https://drive.google.com.example.com/drive/folders/${ID}`, null],
  ["https://drive.google.com/drive/folders/..%2Fsecret", null],
  ["Ski week", null],
  ["", null],
])("reads the folder of %j", (typed, id) => {
  expect(folderIdOf(typed)).toBe(id);
});
