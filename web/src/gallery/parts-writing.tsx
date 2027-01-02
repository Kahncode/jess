import { useState } from "react";

import { Markdown } from "@/components/markdown";
import { MarkdownField } from "@/components/markdown-field";
import { Part } from "@/gallery/frame";

const VISIT = `## Before the visit

Two quotes are **in**, one is ~~late~~ lost.
Ask for the *total*, then read https://forum.example/boilers.

- [x] Measure the cupboard
- [ ] Send the photos
- Ask about
  - the guarantee
  - the \`EN_12828\` papers

1. Compare
2. Choose

| | First | Second |
| --- | --- | ---: |
| Guarantee | 2 years | 5 years |

> We can come on Tuesday.

\`\`\`
total = boiler + removal
\`\`\`

---

It keeps <b>this</b> as text.`;

/** A text in Markdown, and the field it is written in. */
export function Writing() {
  const [notes, setNotes] = useState(VISIT);
  const [empty, setEmpty] = useState("");
  return (
    <>
      <Part name="Text in Markdown: a tag in it is only text, a checkbox is only shown">
        <div className="card">
          <Markdown text={VISIT} />
        </div>
      </Part>
      <Part name="Its field: Write, and Preview in the same space">
        <div className="card">
          <MarkdownField label="Notes" heading={<h2>Notes</h2>} value={notes} onChange={setNotes} />
        </div>
      </Part>
      <Part name="Its field, under a label: nothing written yet">
        <div className="card">
          <MarkdownField label="What you know" value={empty} onChange={setEmpty} />
        </div>
      </Part>
    </>
  );
}
