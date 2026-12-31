// A zip made here, for what a journey brings over: its files stored as they are, which is all it takes to be one.

import { crc32 } from "node:zlib";

// The 1st of January 1980, the first day a zip can say
const DAY = 0x21;

function entry(name: Buffer, content: Buffer): Buffer {
  const fields = Buffer.alloc(26);
  fields.writeUInt16LE(20, 0);
  fields.writeUInt16LE(DAY, 8);
  fields.writeUInt32LE(crc32(content), 10);
  fields.writeUInt32LE(content.length, 14);
  fields.writeUInt32LE(content.length, 18);
  fields.writeUInt16LE(name.length, 22);
  return fields;
}

const signed = (signature: number, ...parts: Buffer[]) => {
  const start = Buffer.alloc(4);
  start.writeUInt32LE(signature);
  return Buffer.concat([start, ...parts]);
};

/** The archive with these files, each its path and its text. */
export function zipOf(files: Record<string, string>): Buffer {
  const local: Buffer[] = [];
  const central: Buffer[] = [];
  let at = 0;
  for (const [path, text] of Object.entries(files)) {
    const [name, content] = [Buffer.from(path), Buffer.from(text)];
    const fields = entry(name, content);
    const file = signed(0x04034b50, fields, name, content);
    const madeBy = Buffer.from([20, 0]);
    // Its comment, disk and attributes: none. Then where it starts
    const rest = Buffer.alloc(14);
    rest.writeUInt32LE(at, 10);
    central.push(signed(0x02014b50, madeBy, fields, rest, name));
    local.push(file);
    at += file.length;
  }
  const list = Buffer.concat(central);
  const end = Buffer.alloc(18);
  end.writeUInt16LE(central.length, 4);
  end.writeUInt16LE(central.length, 6);
  end.writeUInt32LE(list.length, 8);
  end.writeUInt32LE(at, 12);
  return Buffer.concat([...local, list, signed(0x06054b50, end)]);
}
