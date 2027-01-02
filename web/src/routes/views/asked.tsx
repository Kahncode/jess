// What you asked Jess for, under the title of the view it made.

import { useFormat } from "@/shell/format";
import type { View } from "./use-view";

export function AskedFor({ view: { kept, asked } }: { view: View }) {
  const format = useFormat();
  const words = kept?.asked ?? asked;
  if (!words) return null;
  return (
    <p className="small muted">
      You asked for “{words}”{kept && ` on ${format.date(kept.created_at)}`}.
    </p>
  );
}
