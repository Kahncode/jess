# Image prompts

Prompts for Jess's pencil images, run by hand in the Gemini app. Start a chat with the meta prompt, then send one subject. Ask for four variants and pick one.

**The accent is generated in sage green on purpose.** Jess's color is applied afterwards: the image is split into a line layer and an accent layer, and each is filled with a design token. One image then works in light and dark, and with any accent. The accent needs a hue, whichever one: in grayscale, a flat gray shape can't be told apart from pencil shading. Green is the one fact's mask script and the mockup look for.

To judge a result, load it into [the header mockup](mockups/header.html).

## Meta prompt

```text
You are illustrating for a calm, craft-minded software tool. Every image you make follows this house style exactly. I will give you only a SUBJECT each time; the style below never changes.

MEDIUM
A hand drawing in graphite pencil on warm cream paper, scanned flat. Confident, loose, slightly imperfect linework by a skilled illustrator: lines overshoot corners, a few construction lines are left in, nothing is ruler-straight or perfectly symmetrical. Very light shading: a few hatching strokes and a soft smudge, never filled tone.

PALETTE (three things only)
1. Background: one flat, uniform warm cream (#F0ECE1), edge to edge. No vignette, no gradient, no shadows, no paper edges, no border. A very faint paper grain is fine.
2. Line: graphite grey-black (#2F2E2B), with varying pressure.
3. One accent: a single flat shape in muted sage green (#748D78), slightly off-register as in a risograph print. Use the accent exactly once, as the SUBJECT says. No other colors.

COMPOSITION
Square, 1:1. One subject, centered, with generous empty space around it (at least 15% margin on every side) so it can be cut out. Bold enough in its main outline to stay recognizable at 32 pixels.

TONE
Warm, humane, quietly witty. Calm, never cute, never corporate, never menacing.

NEVER
Text, letters, numbers, logos, signatures, watermarks, frames or borders. Gradients, glow, neon, 3D, photorealism, digital airbrushing, heavy shading, busy backgrounds, a stock-icon look.

OUTPUT
One image, square. The cream background must be perfectly flat so it can be removed later.
```

## Subjects: the logo

Both describe the same android, so the choice is the pose.

### android-a: facing you

```text
SUBJECT: The head and neck of a calm android, seen from the front and turned very slightly to one side, the head tilted a few degrees as if caught in the middle of a small nod. The face is androgynous and ageless: it must read as neither a woman nor a man. Smooth bare skull with no hair, no makeup, no eyelashes, ordinary lips, a soft jaw that is neither delicate nor square. The eyes are open, relaxed and looking slightly down and past the viewer, never staring. The expression is attentive, with the faintest hint of amusement. It is clearly a made thing: one panel seam curves from the crown down past the temple, and there is one small round port where each ear would be. No cables, no headset, no microphone. The face is simplified to a few lines, closer to a sketch than a portrait. ACCENT: a flat sage disc behind the head, slightly off-center.
```

### android-b: in profile, looking left

```text
SUBJECT: The head and neck of a calm android in strict side profile, facing LEFT (the nose points to the left edge of the image), the chin dipped slightly as if caught in the middle of a small nod. The face is androgynous and ageless: it must read as neither a woman nor a man. Smooth bare skull with no hair, no makeup, no eyelashes, ordinary lips, a soft jaw that is neither delicate nor square. The eye is open and relaxed. The expression is attentive, with the faintest hint of amusement. It is clearly a made thing: one panel seam curves from the crown down behind the temple, and there is one small round port where the ear would be, with a single short cable curving from it to the back of the neck. No other cables, no headset, no microphone. ACCENT: a flat sage disc behind the head, slightly off-center.
```

### If it comes out wrong

| Problem | Send |
| --- | --- |
| Too feminine | `Same drawing, more androgynous: plainer lips, no lashes, a slightly broader nose and neck.` |
| Too macho | `Same drawing, more androgynous: a softer jaw and brow, a slimmer neck.` |
| Uncanny (mostly A) | `Same drawing, simpler: half the lines in the face, the eyes as two or three strokes each.` |
| Faces right (B) | `Mirror it: the nose must point to the left edge.` |
| Background not flat, or a second color | Start again from the subject; don't retouch |
