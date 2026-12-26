// The pictures Jess can read, by type (jess/commands/captures/files.py has the same, checked by their content).

export const PICTURE_TYPES = [
  "image/jpeg",
  "image/png",
  "image/webp",
  "image/gif",
  "image/heic",
  "image/heif",
];
export const MOST_BYTES = 20 * 1024 * 1024;

/** Its type, or null when Jess can't read it. Some systems give an iPhone's photo no type: its name then says. */
export function pictureType({ type, name }: Pick<File, "type" | "name">): string | null {
  if (PICTURE_TYPES.includes(type)) return type;
  return !type && /\.hei[cf]$/i.test(name) ? "image/heic" : null;
}
