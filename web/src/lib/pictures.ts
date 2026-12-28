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

/** With one message of a chat (jess/chat/pictures.py): which, how many, and how large each. Most models read no HEIC. */
export const SAID_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"];
export const MOST_SAID = 4;
export const MOST_SAID_BYTES = 5 * 1024 * 1024;

/** What is in it, in base64. */
export function base64Of(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const address = reader.result as string;
      resolve(address.slice(address.indexOf(",") + 1));
    };
    reader.onerror = () => {
      reject(reader.error ?? new Error("The picture can't be read"));
    };
    reader.readAsDataURL(file);
  });
}

/** Whether it is one to sort for what it shows; anything else is kept as a file. */
export const isPicture = (file: File) => pictureType(file) !== null && file.size <= MOST_BYTES;

/** Its type, or null when Jess can't read it. Some systems give an iPhone's photo no type: its name then says. */
export function pictureType({ type, name }: Pick<File, "type" | "name">): string | null {
  if (PICTURE_TYPES.includes(type)) return type;
  return !type && /\.hei[cf]$/i.test(name) ? "image/heic" : null;
}
