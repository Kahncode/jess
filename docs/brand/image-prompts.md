# Image prompts

The prompts for Jess's pencil images, kept so that any of them can be made again with a newer model. Version 1 of the logo (Dec 2026) was made in the Gemini app.

**The accent is generated in sage green on purpose.** Jess's color is applied afterward: the image is split into a line layer and an accent layer, and each is filled with a design token ([DESIGN.md](../design/DESIGN.md)). One image then works in light and dark, and with any accent. The accent needs a hue, whichever one: in grayscale, a flat gray shape can't be told apart from pencil shading. Green is the one fact's mask script looks for.

**Make it again when** the background is not flat, the accent is not one solid, clear green, or there is text in the picture.

## The logo

Open a new chat, attach fact's logo (`brand/pencil/logomark.png` in the fact repository) and send this. No meta prompt: the attached image carries the style.

```text
Draw the sibling of the attached android: same pencil style, same flat cream background, same level of mechanical detail, same strict side profile, with one flat green disc behind the head. But it is a different individual, and it faces LEFT: the nose points to the left edge of the image.

A calm cyborg woman, serene, eyes half closed, and clearly a machine: the face is a smooth plate ending at a visible seam in front of the ear, and the skull and neck behind it are panels, seams and struts.

What differs from the attached one: a larger round port at the ear, and thin cables that fall short and straight from the back of the skull and stop at the nape, instead of flowing back.

The neck fades out in loose pencil lines. Nothing below it: no shoulders, no clothes. No real hair. Square image, no text.
```

The result is [logo.jpg](../../brand/pencil/logo.jpg), the source of the logo's masks.

## Any other image

Open a new chat, paste the meta prompt once, then send `SUBJECT: ...` with one scene, ending with `ACCENT:` and the one thing that is green. Ask for four variants and pick one. fact's `docs/brand/image-prompts.md` has examples.

### Meta prompt

```text
You are illustrating for a calm, craft-minded software tool. Every image you make follows this house style exactly. I will give you only a SUBJECT each time; the style below never changes.

MEDIUM
A hand drawing in graphite pencil on warm cream paper, scanned flat. Confident, loose, slightly imperfect linework by a skilled illustrator: lines overshoot corners, a few construction lines are left in, nothing is ruler-straight or perfectly symmetrical. Very light shading: a few hatching strokes and a soft smudge, never filled tone.

PALETTE (three things only)
1. Background: one flat, uniform warm cream (#F0ECE1), edge to edge. No vignette, no gradient, no shadows, no paper edges, no border. A very faint paper grain is fine.
2. Line: graphite grey-black (#2F2E2B), with varying pressure.
3. One accent: a single flat shape in muted sage green (#748D78), slightly off-register as in a risograph print. Use the accent exactly once, as the SUBJECT says, solid and even from edge to edge, with no texture or shading. No other colors.

COMPOSITION
Square, 1:1. One subject, centered, with generous empty space around it (at least 15% margin on every side) so it can be cut out. Bold enough in its main outline to stay recognizable at 32 pixels.

TONE
Warm, humane, quietly witty. Calm, never cute, never corporate, never menacing.

NEVER
Text, letters, numbers, logos, signatures, watermarks, frames or borders. Gradients, glow, neon, 3D, photorealism, digital airbrushing, heavy shading, busy backgrounds, a stock-icon look.

OUTPUT
One image, square. The cream background must be perfectly flat so it can be removed later.
```
