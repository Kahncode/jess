// The pictures that go with what is typed in a chat: attached, pasted or dropped, and why one can't be.

import { type ClipboardEvent, type DragEvent, useState } from "react";

import { MOST_SAID, MOST_SAID_BYTES, SAID_TYPES } from "@/lib/pictures";
import type { Talk } from "./use-talk";

export interface Attaching {
  pictures: readonly File[];
  /** Why the last ones couldn't be. */
  refused: string | null;
  take: (files: readonly File[]) => void;
  remove: (picture: File) => void;
}

function problem(files: readonly File[], total: number): string | null {
  if (files.some((file) => !SAID_TYPES.includes(file.type)))
    return "I can only take pictures: JPEG, PNG, WebP or GIF.";
  if (files.some((file) => file.size > MOST_SAID_BYTES))
    return "This picture is over 5 MB. Send a smaller one.";
  return total > MOST_SAID ? `${String(MOST_SAID)} pictures at most in one message.` : null;
}

/** The pictures that go with what is typed. */
export function useAttaching({ pictures, setPictures }: Talk): Attaching {
  const [refused, setRefused] = useState<string | null>(null);
  return {
    pictures,
    refused,
    take: (files) => {
      const why = problem(files, pictures.length + files.length);
      setRefused(why);
      if (!why) setPictures([...pictures, ...files]);
    },
    remove: (picture) => {
      setRefused(null);
      setPictures(pictures.filter((each) => each !== picture));
    },
  };
}

/** A picture pasted in the field; text is pasted as usual. */
export const pasted =
  ({ take }: Attaching) =>
  (event: ClipboardEvent) => {
    const files = [...event.clipboardData.files];
    if (!files.length || event.clipboardData.getData("text/plain")) return;
    event.preventDefault();
    take(files);
  };

export const dropped =
  ({ take }: Attaching) =>
  (event: DragEvent) => {
    event.preventDefault();
    const files = [...event.dataTransfer.files];
    if (files.length) take(files);
  };
