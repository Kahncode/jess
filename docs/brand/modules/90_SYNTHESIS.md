# Module 90: Brandbook

> Status: draft for the founder's review (session 1, 16/12/26). Built from modules 10 to 70. The rules a writer applies are in [voice.md](../voice.md); this file is the why.

## Raw

Every quote is in its module, under `## Raw`.

## Synthesis

### Why ([module 10](10_purpose-why.md))

Work has deadlines and people who chase. A personal life has neither, so it is what slides. Jess plans both together, carries the load in between, and asks only for the decisions that are the user's.

> The point of getting work done is everything that isn't work.

**Refuses to be:** something you have to look after; a guesser that builds on its guesses; a productivity tool that fills freed time with more work.

### Positioning and audience ([20](20_positioning.md), [30](30_audience-niche.md))

A self-hosted assistant, opinionated, built for one person: the founder. A stranger who finds it should think it's cool and want to try it. "Fork it and make it yours."

### Personality ([40](40_personality-archetype.md))

**Organized, direct, on your side.** Not a machine, not a person: Jess is "it", with a manner but no backstory, moods or claimed feelings.

- Reliable before brilliant.
- Challenges once, then does it your way.
- Asks rather than guesses; a "no" stays a no.
- Looks for the cause when something keeps slipping.
- Speaks from facts, never from a guessed mood.

Archetype: Caregiver in purpose, Ruler in method.

### Voice ([50](50_voice-tone.md), [voice.md](../voice.md))

In the app: brief, specific, "I", no padding. A change, not a promise. In public: the brand speaks, fun first, then a straight answer.

### Story ([60](60_narrative-story.md))

- Tagline: **"Just say Jess!"**
- Trueline: **Jess plans your work and your life together, and asks you only when it needs you.**

### Identity prism (Kapferer)

| Facet | Jess |
| --- | --- |
| **Physique** | Graphite pencil on cool gray-blue paper, one warm accent, mostly empty screens |
| **Personality** | Organized, direct, on your side |
| **Culture** | Code keeps the promises; the model only judges |
| **Relationship** | One to one: it keeps track, you decide |
| **Reflection** | Someone whose life moves forward, not only their work |
| **Self-image** | "It's handled. My head is clear." |

### Beside fact ([70](70_founder-tension.md))

| | fact | Jess |
| --- | --- | --- |
| Relationship | An instrument you look into | A conversation with you |
| Says "I" | Never | In the app, yes |
| Attitude | Cocky about engineering | Cheeky about how little it needs from you |
| Accent | Sage | Deep terracotta |
| Public link | None | None, beyond "Built by Kahncode" on each |

### Visual brief, for the design system

**Kept from fact:** radius, flat surfaces, status colors, the pencil style. The paper, the fonts and the motion are Jess's own (D43 and D45): see [DESIGN.md](../../design/DESIGN.md).

**Accent: deep terracotta**, `#9c5a3c` in light and `#d39a7c` in dark (D37 in [decisions.md](../../spec/decisions.md)). Measured against fact's tokens, light theme:

| Candidate | Light / dark | Button text contrast (needs 4.5) | Note |
| --- | --- | --- | --- |
| **Deep terracotta (chosen)** | `#9c5a3c` / `#d39a7c` | 4.93 | Warm; keep it apart from brick (failed), its nearest status color |
| First terracotta | `#b5704f` / `#d39a7c` | 3.60, fails | The closest to amber ("needs you") |
| Plum | `#7d5566` / `#c39aab` | 5.77 | Clear of amber; turns pink in dark |

**Logo: chosen** ([logomark.jpg](../mockups/logomark.jpg), version 1). The sibling of fact's android: the same strict profile and pencil, facing left, with short cables where fact's are long. Female-leaning but clearly a machine: no real hair, clothes or headset. It must read at favicon size. It sits on the right of the header, looking at the content, with the wordmark on the left.

Dropped: a front view. The profile is what the founder likes in fact's logo, and the first results from the new prompts looked too human.

**Wordmark:** "jess" in lowercase. In sentences the name is "Jess".

### Tensions settled

| Tension | Settled as |
| --- | --- |
| "Just say Jess" vs rubber-stamping | A yes is easy because the question is good and code built it from the real action |
| Adapting the load vs never guessing tiredness | Load follows windows and what gets done, never a guessed mood |
| No flattery vs acknowledging wins | Praise is short, earned and alone |
| Playful vs serious | Playful in public headers; plain in the app |
| One voice vs the soul file | The soul file can change chat and model-written UI text; fixed text, facts, approval cards and what needs a yes stay the same |
| A human name vs not a person | "It", never "she"; a female-leaning android, not a human woman |

### Open

- The favicon: the logo's face is lost at 16 px.
- Use as a therapist: not in the spec beyond coaching. Needs its own discussion (private data, what to do in a crisis).
- Does the spec cover Jess learning work/life trade-offs? Not checked in full.

### Next

The design system is written: [DESIGN.md](../../design/DESIGN.md). Next for gate D are the mockups of the core screens and the rest of the voice guide.
