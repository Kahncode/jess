// Pictures you attach, paste or drop (features §5): on the device first, as all you add.

import { useState } from "react";

import { MOST_BYTES, pictureType } from "@/lib/pictures";
import { useAdding } from "@/shell/adding/context";

/** Pictures you attach, paste or drop, and why one can't be. */
export function usePictures() {
  const { addPictures } = useAdding();
  const [refused, setRefused] = useState<string | null>(null);
  const take = (files: readonly File[]) => {
    if (files.some((file) => !pictureType(file)))
      setRefused("I can only take pictures: JPEG, PNG, WebP, GIF or HEIC.");
    else if (files.some((file) => file.size > MOST_BYTES))
      setRefused("This picture is over 20 MB. Send a smaller one.");
    else {
      setRefused(null);
      addPictures(files).catch(() => {
        setRefused("I couldn't save this picture on your device. Try again.");
      });
    }
  };
  return { take, refused };
}
