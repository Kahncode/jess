import type { CSSProperties } from "react";

import { type PencilName, pencilMask } from "@/components/pencil-images";

/**
 * A pencil image (docs/design/DESIGN.md, Pencil images): the two masks `scripts/pencil_masks.py` made from its source,
 * stacked, the accent filled with `--accent` and the pencil over it with `--ink`. The tokens color it, so it follows the
 * mode and a user's theme, with no square behind it. Each mask is fitted whole in its box and centered. With `alt` it
 * is an image of that name; without, it is decorative and hidden from assistive technology.
 */
export function PencilImage({ name, alt, size }: { name: PencilName; alt?: string; size: number }) {
  const label = alt ? { role: "img", "aria-label": alt } : { "aria-hidden": true };
  return (
    <span
      {...label}
      className="pencil-image"
      data-pencil={name}
      style={{ width: `${String(size)}px` }}
    >
      {(["accent", "line"] as const).map((layer) => (
        <span
          key={layer}
          data-layer={layer}
          style={{ "--mask": `url("${pencilMask(name, layer)}")` } as CSSProperties}
        />
      ))}
    </span>
  );
}
