# Design system

> **Not written yet.** These are notes for whoever runs the `design-system` skill, which replaces this file. Keep the pencil images section, or move it into the result.

## Inputs

- The [brandbook](../brand/modules/90_SYNTHESIS.md) (visual brief) and the [voice guide](../brand/voice.md).
- fact's design system, which Jess's is derived from: `docs/web/design/DESIGN.md` in the fact repository. Keep its tokens; the accent is deep terracotta, `#9c5a3c` in light and `#d39a7c` in dark.
- What design gate D asks for: [the plan](../plan/00-implementation-plan.md).
- The [logo and accent mockup](../brand/mockups/header.html).

Settled (D37 in [decisions.md](../spec/decisions.md)): the accent, and the logo on the right of the header. Still to do: the favicon (Small sizes, below).

## Pencil images: one drawing, colored by tokens

A generated image is a **source** and is never shipped. It has three colors: a flat cream background, graphite lines and one green accent. A script splits it into two masks, and the page fills each with a token:

| Mask | Holds | Filled with |
| --- | --- | --- |
| `<name>-line.webp` | How strongly each pixel is pencil | `--ink` |
| `<name>-accent.webp` | How much of it is the accent, whole under the lines | Jess's accent token |

So one image follows the theme, and a change of accent needs no new image.

**The code exists in fact; bring it over when the front end starts (M0 or M1), don't rewrite it:**

| In the fact repository | What it does |
| --- | --- |
| `scripts/pencil_masks.py`, `scripts/tests/test_pencil_masks.py` | Makes the masks, cropped to the drawing. `--check` for CI, `--hook` for pre-commit |
| `web/src/components/pencil-image.tsx`, `web/src/lib/pencil.ts` | `PencilImage`: two stacked elements using CSS `mask-image` |
| `docs/spec/20-site.md`, Illustrations | The reasons and the rules |

What changes for Jess:

- The output folders: Jess has one app and no site.
- `PencilImage` fills the accent with Jess's token in place of `--sage`.
- Sources move out of `docs/` to `brand/pencil/`, starting with [logomark.jpg](../brand/mockups/logomark.jpg). The script already handles that image as it is.
- `ACCENT_SPAN`: consider 0.5 in place of 0.7. At 0.7, a pale green left blotches in two of fact's masks; at 0.5 both came out solid.

The prompts are in [image-prompts.md](../brand/image-prompts.md).

**Small sizes:** the logo's face is lost at 16 px, so the favicon needs a tighter crop. fact also had a script for tighter cropping (from the founder's memory, not located yet): look for it in the fact repository before writing one.
