// Files you attach, paste or drop (features §5, §5b): on the device first, as all you add.

import { useState } from "react";

import { useAdding } from "@/shell/adding/context";

// The most Jess can be set to take (sources.max_file_mb, jess/settings.py). It says itself when it takes less
const MOST_BYTES = 200 * 1024 * 1024;

const named = (files: readonly File[]) => files.map(({ name }) => `"${name}"`).join(", ");

/** Take files, each on its own, and say which can't be. */
export function useFiles() {
  const { addFile } = useAdding();
  const [refused, setRefused] = useState<string | null>(null);
  const take = async (files: readonly File[]) => {
    setRefused(null);
    const large = files.filter(({ size }) => size > MOST_BYTES);
    const lost: File[] = [];
    for (const file of files)
      if (!large.includes(file)) await addFile(file).catch(() => lost.push(file));
    const said = [
      large.length ? `Over 200 MB, which is more than I can take: ${named(large)}.` : null,
      // Also what a folder dropped gives
      lost.length ? `I couldn't save this on your device: ${named(lost)}. Try again.` : null,
    ].filter(Boolean);
    setRefused(said.length ? said.join(" ") : null);
  };
  return { take: (files: readonly File[]) => void take(files), refused };
}
