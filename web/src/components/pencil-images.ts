// The pencil images the app shows, and where their masks are: `web/design/assets/`, written from the sources in
// `brand/pencil/` by `scripts/pencil_masks.py`. Vite gives each mask its hashed address.
const MASKS = import.meta.glob<string>("../../design/assets/*-{line,accent}.webp", {
  eager: true,
  query: "?url",
  import: "default",
});

/** An image with masks in `web/design/assets/`. */
export type PencilName = "logo";

/** Its two masks: the accent under, the pencil over. */
export type PencilLayer = "accent" | "line";

/** The address of one of an image's masks. */
export function pencilMask(name: PencilName, layer: PencilLayer): string {
  const url = MASKS[`../../design/assets/${name}-${layer}.webp`];
  if (!url)
    throw new Error(`no ${layer} mask for the pencil image ${name}: run scripts/pencil_masks.py`);
  return url;
}
