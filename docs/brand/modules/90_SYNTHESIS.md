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
| **Physique** | Graphite pencil on cream paper, one warm accent, mostly empty screens |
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
| Accent | Sage | Terracotta, proposed |
| Public link | None | None, beyond "Built by Kahncode" on each |

### Visual brief, for the design system

**Kept from fact:** paper, ink, line, radius, shadows, the pencil style.

**Accent:** not chosen. Measured against fact's tokens, light theme:

| Candidate | Light / dark | Button text contrast (needs 4.5) | Note |
| --- | --- | --- | --- |
| Terracotta from [decisions.md, Visual direction](../../spec/decisions.md) | `#b5704f` / `#d39a7c` | 3.60, fails | The closest to amber ("needs you") |
| Deep terracotta | `#9c5a3c` / `#d39a7c` | 4.93 | Keeps the idea; closer to brick (failed), and browner |
| Plum | `#7d5566` / `#c39aab` | 5.77 | Clear of amber; turns pink in dark, which may read as feminine |

**Logo:** an android, drawn in fact's style but clearly another one. Candidates to mock up:

- **A. Facing the viewer**, head slightly tilted, as if nodding. Risk: uncanny.
- **B. In profile, looking left.** At the top left of a page it looks off the edge, so try it on the right, or use the wordmark there.

For both: androgynous, with no makeup, hairstyle, heavy jaw or headset; neither a feminine assistant nor a macho robot; fewer cables than fact's. It must read at favicon size.

**Wordmark:** "jess" in lowercase. In sentences the name is "Jess".

### Tensions settled

| Tension | Settled as |
| --- | --- |
| "Just say Jess" vs rubber-stamping | A yes is easy because the question is good and code built it from the real action |
| Adapting the load vs never guessing tiredness | Load follows windows and what gets done, never a guessed mood |
| No flattery vs acknowledging wins | Praise is short, earned and alone |
| Playful vs serious | Playful in public headers; plain in the app |
| One voice vs the soul file | The soul file can change chat and model-written UI text; fixed text, facts, approval cards and what needs a yes stay the same |
| A human name vs not a person | "It", never "she"; an android, not a human face |

### Open

- Logo and accent: see Next.
- Use as a therapist: not in the spec beyond coaching. Needs its own discussion (private data, what to do in a crisis).
- Does the spec cover Jess learning work/life trade-offs? Not checked in full.

### Next

1. Generate android A and B with [image-prompts.md](../image-prompts.md).
2. Load them into [the mockup](../mockups/header.html); choose the android, its side of the header and the accent.
3. Save the chosen image in the repository and record the choices here. If the accent isn't the one in `decisions.md`, update it there.
4. Run the `design-system` skill with this file, [voice.md](../voice.md) and fact's design system as input.
